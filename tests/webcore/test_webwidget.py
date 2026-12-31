"""Tests of the web renderer of a view that a script draws, and of the script's files."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import contextlib
import json
import re
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Generic, Literal, Optional, TypeVar, cast

import attrs
from typing_extensions import override

import composeui as cui
from composeui.core._views.base import view_fields
from composeui.core.registry import RendererType
from composeui.core.renderer import MissingRefreshAttributeFunctionError, RendererContainer
from composeui.core.signal import SignalNoArgs
from composeui.webcore._renderers.forms import WebFormLabelRenderer
from composeui.webcore._renderers.webwidget import (
    RefusedValueError,
    WebWidgetRenderer,
    value_json,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.headers import page_policy
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    WebRenderer,
    handle_event,
    render_dirty,
)
from tests.knob import KnobFormMainView, KnobMainView, KnobRowView, KnobView
from tests.webcore.support import _Browser, _Element, _element, _find, _swapped, _widget_id

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from starlette.testclient import TestClient

    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx

_FILES = "/_composeui/widget-files/tests_knob.knob/"


def _renderer(view: cui.View) -> WebWidgetRenderer:
    assert isinstance(view.renderer, WebWidgetRenderer)
    return view.renderer


def _takes_events(view: cui.View) -> bool:
    assert isinstance(view.renderer, WebRenderer)
    return view.renderer.takes_events


def _sent(markup: str, view: cui.View) -> dict[str, Any]:
    """Get the values of the fields of `view` in `markup`, "" for the view's own state."""
    widget_id = _widget_id(view.renderer)
    values: dict[str, Any] = {}
    if _find(markup, f"{widget_id}-state") is not None:
        values[""] = _element(markup, f"{widget_id}-state").attributes
    for field in view_fields(type(view)):
        part = _find(markup, f"{widget_id}-field-{field.name}")
        if part is not None:
            text = part.attributes.get("data-value", part.attributes.get("value"))
            values[field.name] = json.loads(text or "")
    return values


@pytest.fixture
def knob_view() -> KnobMainView:
    main_view = KnobMainView()
    main_view.render(RendererType.WEB)
    return main_view


def test_the_page_gets_the_fields_of_the_view_but_the_private_ones(knob_view: KnobMainView) -> None:
    html = _renderer(knob_view.knob).to_html()

    sent = _sent(html, knob_view.knob)
    del sent[""]
    assert sent == {"title": "Knob", "value": 3, "maximum": 100, "unit": "bar"}
    assert "kept on the server" not in html


@cui.define_view
class _CountedKnobView(KnobView):
    count: int = 4
    counted: SignalNoArgs = attrs.field(factory=SignalNoArgs, metadata={cui.JS_EVENT: True})


def test_a_field_that_a_subclass_adds_for_its_data_stays_on_the_server() -> None:
    knob = _CountedKnobView()
    knob.render(RendererType.WEB)
    assert set(_sent(_renderer(knob).to_html(), knob)) == {"", "title", "value", "maximum", "unit"}


def test_an_answer_brings_only_the_fields_that_changed(knob_view: KnobMainView) -> None:
    """A large field, such as a figure's data, doesn't go again with each small change."""
    knob = knob_view.knob
    renderer = _renderer(knob)
    with collect_dirty() as dirty:
        knob.unit = "psi"
        knob.maximum = 50
    html = render_dirty(dirty)

    assert _sent(html, knob) == {"maximum": 50, "unit": "psi"}
    _swapped(html, f"{renderer.widget_id}-field-unit")
    # the element that the script draws in never goes: a swap would end the widget
    assert _find(html, renderer.widget_id) is None

    with collect_dirty() as dirty:
        knob.is_visible = False
        knob.is_enabled = False
        knob.tooltip = "Turn me"
    html = render_dirty(dirty)
    sent = _sent(html, knob)
    assert set(sent) == {"", "value"}
    assert (sent[""]["data-hidden"], sent[""]["data-enabled"]) == ("true", "false")
    assert sent[""]["data-title"] == "Turn me"
    assert "disabled" in _element(html, f"{renderer.widget_id}-field-value").attributes


@cui.define_view
class _BoxView(cui.VerticalView):
    knob: KnobView = cui.child(KnobView)


def test_the_script_sets_nothing_while_its_container_is_hidden() -> None:
    """The server refuses its post, as of any widget that the page doesn't show."""
    box = _BoxView()
    box.render(RendererType.WEB)
    with collect_dirty() as dirty:
        box.is_visible = False
    field = _element(render_dirty(dirty), f"{_renderer(box.knob).widget_id}-field-value")
    assert "disabled" in field.attributes


def test_a_lost_answer_s_fields_go_again_and_a_page_lost_whole_gets_all(
    knob_view: KnobMainView,
) -> None:
    knob = knob_view.knob
    renderer = _renderer(knob)
    with collect_dirty() as dirty:
        knob.unit = "psi"
        lost = renderer.changed_parts()
        render_dirty(dirty)
    with collect_dirty() as dirty:
        renderer.show_again(lost)
    assert _sent(render_dirty(dirty), knob) == {"unit": "psi"}

    with collect_dirty() as dirty:
        renderer.show_again()
    assert set(_sent(render_dirty(dirty), knob)) == {"", "title", "value", "maximum", "unit"}


def test_the_page_s_value_reaches_the_view_and_its_signal_once(knob_view: KnobMainView) -> None:
    knob = knob_view.knob
    turns: list[int] = []
    knob.value_changed.connect(turns.append)

    fragments = handle_event(_renderer(knob), "input", {"field": "value", "value": "12"})
    assert (knob.value, turns, knob_view.status.text) == (12, [12], "Turned to 12")
    assert _sent(fragments, knob) == {}  # the page has it already
    handle_event(_renderer(knob), "input", {"field": "value", "value": "12"})
    assert turns == [12]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("maximum", "7"),  # not JS_TWO_WAY
        ("is_enabled", "false"),
        ("_note", '"read"'),
        ("missing", "1"),
        ("value", '"12"'),
        ("value", "12.5"),
        ("value", "true"),
        ("value", "null"),
        ("value", "NaN"),
        ("value", "[1]"),
        ("value", "not JSON"),
        ("value", ""),
        pytest.param("value", "[" * 100_000, id="nested too deep"),  # Windows limits an id
    ],
)
def test_a_value_that_the_field_can_t_take_is_refused(
    knob_view: KnobMainView, field: str, value: str
) -> None:
    knob = knob_view.knob
    turns: list[int] = []
    knob.value_changed.connect(turns.append)
    before = (knob.value, knob.maximum, knob.is_enabled)

    with pytest.raises(RefusedValueError):
        handle_event(_renderer(knob), "input", {"field": field, "value": value})

    assert (knob.value, knob.maximum, knob.is_enabled) == before
    assert turns == []


def test_each_event_of_the_script_emits_its_signal(knob_view: KnobMainView) -> None:
    """A second click on the same point tells the app again, unlike a value set again."""
    renderer = _renderer(knob_view.knob)
    marks: list[int] = []
    knob_view.knob.marked.connect(marks.append)

    handle_event(renderer, "emit", {"signal": "marked", "value": "3"})
    answer = handle_event(renderer, "emit", {"signal": "marked", "value": "3"})
    assert marks == [3, 3]
    assert "Marks: 3 at 3; 3 at 3;" in answer
    handle_event(renderer, "emit", {"signal": "cleared"})
    assert knob_view.marks.text == "Marks:"


@pytest.mark.parametrize(
    "form",
    [
        {"signal": "value_changed", "value": "3"},  # not JS_EVENT
        {"signal": "title", "value": '"3"'},
        {"signal": "missing"},
        {},
        {"signal": "marked"},
        {"signal": "marked", "value": '"3"'},
        {"signal": "marked", "value": "3.5"},
        {"signal": "marked", "value": "null"},
        {"signal": "marked", "value": "not JSON"},
        {"signal": "cleared", "value": "3"},
    ],
)
def test_an_event_that_the_signal_can_t_take_is_refused(
    knob_view: KnobMainView, form: dict[str, str]
) -> None:
    knob = knob_view.knob
    emitted: list[int] = []
    knob.marked.connect(emitted.append)
    knob.value_changed.connect(emitted.append)
    knob.cleared.connect(lambda: emitted.append(0))

    with pytest.raises(RefusedValueError):
        handle_event(_renderer(knob), "emit", form)

    assert emitted == []


def test_the_script_emits_only_the_signals_that_its_own_class_marks() -> None:
    """The script of a view of ComposeUI's key knows nothing of what a subclass adds."""
    knob = _CountedKnobView()
    knob.render(RendererType.WEB)
    assert 'data-events="[&#34;marked&#34;, &#34;cleared&#34;]"' in _renderer(knob).to_html()
    with pytest.raises(RefusedValueError, match="has no JS_EVENT signal 'counted'"):
        handle_event(_renderer(knob), "emit", {"signal": "counted"})


def test_an_event_takes_one_of_the_texts_that_its_signal_names(tmp_path: Path) -> None:
    (tmp_path / "lever.js").write_text("", encoding="utf-8")

    @cui.define_view(
        renderer_key="tests_webwidget.lever", web=cui.WebWidget(folder=tmp_path, script="lever.js")
    )
    class _Lever(cui.View):
        pulled: cui.Signal[Literal["left", "right"]] = attrs.field(
            factory=cui.Signal, metadata={cui.JS_EVENT: True}
        )

    lever = _Lever()
    lever.render(RendererType.WEB)
    sides: list[str] = []
    lever.pulled.connect(sides.append)
    handle_event(_renderer(lever), "emit", {"signal": "pulled", "value": '"left"'})
    with pytest.raises(RefusedValueError, match='can\'t emit the value "up"'):
        handle_event(_renderer(lever), "emit", {"signal": "pulled", "value": '"up"'})
    assert sides == ["left"]


def test_a_signal_of_two_values_can_t_be_an_event(tmp_path: Path) -> None:
    (tmp_path / "pad.js").write_text("", encoding="utf-8")

    @cui.define_view(
        renderer_key="tests_webwidget.pad", web=cui.WebWidget(folder=tmp_path, script="pad.js")
    )
    class _Pad(cui.View):
        moved: cui.Signal[int, int] = attrs.field(factory=cui.Signal, metadata={cui.JS_EVENT: True})

    with pytest.raises(TypeError, match=r"_Pad\.moved is JS_EVENT: its signal can have one"):
        _Pad().render(RendererType.WEB)


@attrs.frozen
class _Mark:
    x: float
    note: Optional[str] = None


def _upper(_view: Any, _field: Any, value: str) -> str:
    return value.upper()


@pytest.fixture
def photo(tmp_path: Path) -> cui.View:
    """Render a view whose fields hold records, a limit, and a value that a hook changes."""
    (tmp_path / "photo.js").write_text("", encoding="utf-8")

    @cui.define_view(
        renderer_key="tests_photo.photo", web=cui.WebWidget(folder=tmp_path, script="photo.js")
    )
    class _PhotoView(cui.View):
        marks: list[_Mark] = attrs.field(factory=list, metadata={cui.JS_TWO_WAY: True})
        zoom: float = attrs.field(
            default=1.0, validator=attrs.validators.ge(1.0), metadata={cui.JS_TWO_WAY: True}
        )
        code: str = attrs.field(default="A", on_setattr=_upper, metadata={cui.JS_TWO_WAY: True})
        marks_changed: cui.Signal[list[_Mark]] = attrs.field(factory=cui.Signal)
        zoom_changed: cui.Signal[float] = attrs.field(factory=cui.Signal)
        code_changed: cui.Signal[str] = attrs.field(factory=cui.Signal)

    view = _PhotoView()
    view.render(RendererType.WEB)
    return view


def test_a_field_of_records_takes_the_page_s_records(photo: Any) -> None:
    posted = [{"x": 2, "note": "crack"}, {"x": 0.5, "note": None}]
    handle_event(_renderer(photo), "input", {"field": "marks", "value": json.dumps(posted)})
    assert photo.marks == [_Mark(2.0, "crack"), _Mark(0.5)]

    refused: list[Any] = [[{"x": 1, "note": None, "more": 1}], [{"x": True, "note": None}], {}]
    for wrong in refused:
        with pytest.raises(RefusedValueError):
            handle_event(_renderer(photo), "input", {"field": "marks", "value": json.dumps(wrong)})
    assert len(photo.marks) == 2


def test_a_value_that_the_view_refuses_or_changes_goes_back_to_the_page(photo: Any) -> None:
    """Else the widget would go on showing what the view doesn't hold."""
    zooms: list[float] = []
    codes: list[str] = []
    photo.zoom_changed.connect(zooms.append)
    photo.code_changed.connect(codes.append)

    fragments = handle_event(_renderer(photo), "input", {"field": "zoom", "value": "0.5"})
    assert (photo.zoom, zooms, _sent(fragments, photo)) == (1.0, [], {"zoom": 1.0})

    fragments = handle_event(_renderer(photo), "input", {"field": "code", "value": '"b"'})
    assert (photo.code, codes, _sent(fragments, photo)) == ("B", ["B"], {"code": "B"})
    # back to what the view had: nothing changed for the app
    fragments = handle_event(_renderer(photo), "input", {"field": "code", "value": '"b"'})
    assert (codes, _sent(fragments, photo)) == (["B"], {"code": "B"})


def test_a_field_that_json_can_t_hold_and_a_view_that_holds_views_say_so(tmp_path: Path) -> None:
    (tmp_path / "box.js").write_text("", encoding="utf-8")
    widget = cui.WebWidget(folder=tmp_path, script="box.js")

    @cui.define_view(renderer_key="tests_box.ratio", web=widget)
    class _RatioView(cui.View):
        ratio: Any = attrs.field(default=b"1")

    @cui.define_view(renderer_key="tests_box.box", web=widget)
    class _BoxView(cui.View):
        name: cui.LabelView = cui.child(cui.LabelView)

    @cui.define_view(renderer_key="tests_box.lamp", web=widget)
    class _LampView(cui.View):
        is_dark: bool = False

    @cui.define_view(renderer_key="tests_box.tags", web=widget)
    class _TagsView(cui.View):
        set: str = ""

    ratio = _RatioView()
    ratio.render(RendererType.WEB)
    with pytest.raises(TypeError, match=r"_RatioView\.ratio can't go to the page as JSON"):
        _renderer(ratio).to_html()
    with pytest.raises(TypeError, match=r"_LampView\.is_dark: the page gives the script its own"):
        _LampView().render(RendererType.WEB)
    with pytest.raises(TypeError, match=r"_TagsView\.set: the page gives the script its own"):
        _TagsView().render(RendererType.WEB)


def test_a_missing_measure_reaches_the_script_as_null_and_the_page_still_loads() -> None:
    main_view = KnobMainView()
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        main_view.knob.maximum = cast("int", float("nan"))
        page = client.get("/")
    assert page.status_code == 200
    assert _sent(page.text, main_view.knob)["maximum"] is None


def _row_field(row: cui.FormRowView) -> WebWidgetRenderer:
    assert isinstance(row.renderer, RendererContainer)
    field = row.renderer.get_renderer("field")
    assert isinstance(field, WebWidgetRenderer)
    return field


def test_a_form_row_s_script_gets_its_own_fields_and_the_row_names_it() -> None:
    main_view = KnobFormMainView()
    main_view.render(RendererType.WEB)
    row = main_view.form.angle
    field = _row_field(row)
    html = field.to_html()

    names = {
        name
        for name in ("title", "value", "unit", "minimum", "maximum", "step", "is_filled", "label")
        if _find(html, f"{field.widget_id}-field-{name}") is not None
    }
    # not the row's own, nor a setting of the slider that a study leaves out
    assert names == {"title", "value", "unit", "minimum", "maximum", "step"}
    root = _element(html, field.widget_id).attributes
    assert isinstance(row.renderer, RendererContainer)
    label, log = (_widget_id(row.renderer.get_renderer(part)) for part in ("label", "log"))
    assert root["role"] == "group"
    assert root["aria-labelledby"] == f"{label}-text"
    assert root["aria-describedby"] == log


def test_a_form_row_tells_its_script_its_error_its_label_and_its_help() -> None:
    main_view = KnobFormMainView()
    main_view.render(RendererType.WEB)
    row = main_view.form.angle
    field = _row_field(row)
    field.to_html()
    state_id = f"{field.widget_id}-state"

    html = handle_event(field, "input", {"field": "value", "value": "91"})
    assert _element(html, state_id).attributes["data-invalid"] == "true"
    # the script's element stays, and the value that the page posted doesn't go back
    assert _find(html, field.widget_id) is None
    assert _find(html, f"{field.widget_id}-field-value") is None

    with collect_dirty() as dirty:
        row.value = 10
        row.run_validator()
        row.label = cui.FormLabel("Angle", help="From the wall")
    state = _element(render_dirty(dirty), state_id).attributes
    assert state["data-invalid"] == "false"
    assert isinstance(row.renderer, RendererContainer)
    label = row.renderer.get_renderer("label")
    assert isinstance(label, WebFormLabelRenderer)
    log_id = _widget_id(row.renderer.get_renderer("log"))
    assert state["data-descriptions"] == f"{label.help_id} {log_id}"

    with collect_dirty() as dirty:
        row.label = None
    assert _element(render_dirty(dirty), state_id).attributes["data-label"] == ""


@pytest.mark.parametrize("qt", [None, "tests.angle_qt:QtAngle"])
def test_a_setting_declared_again_by_a_class_with_a_script_reaches_the_scripts_below(
    tmp_path: Path, qt: Optional[str]
) -> None:
    """Also past a class without a script, whose own declaration keeps it on the server."""
    (tmp_path / "bar.js").write_text("", encoding="utf-8")
    widget = cui.WebWidget(folder=tmp_path, script="bar.js")

    @cui.define_view(renderer_key="tests_bar.first", web=widget)
    class _First(cui.FormFilePathInputView):
        extensions: dict[str, tuple[str, ...]] = attrs.field(factory=dict)

    @cui.define_view(renderer_key="tests_bar.plain", qt=qt)
    class _Plain(_First):
        server_roots: tuple[Path, ...] = (tmp_path,)

    @cui.define_view(renderer_key="tests_bar.last", web=widget)
    class _Last(_Plain):
        pass

    row = _Last()
    row.render(RendererType.WEB)
    html = _row_field(row).to_html()
    assert _find(html, f"{_row_field(row).widget_id}-field-extensions") is not None
    assert str(tmp_path) not in html


def test_what_a_subclass_adds_for_its_qt_widget_stays_on_the_server(tmp_path: Path) -> None:
    """Its key names its own renderer on Qt; the page shows the script of the view it subclasses."""
    (tmp_path / "bar.js").write_text("", encoding="utf-8")
    widget = cui.WebWidget(folder=tmp_path, script="bar.js")

    @cui.define_view(renderer_key="tests_bar.shown", web=widget)
    class _Shown(cui.View):
        level: int = 3

    @cui.define_view(renderer_key="tests_bar.qt", qt="tests.angle_qt:QtAngle")
    class _WithQt(_Shown):
        folder: Path = tmp_path
        level: int = 4

    view = _WithQt()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebRenderer)
    html = view.renderer.to_html()
    assert _find(html, f"{view.renderer.widget_id}-field-level") is not None
    assert str(tmp_path) not in html

    # a subclass that takes the script's key back gives it its own fields, not those added for Qt
    @cui.define_view(renderer_key="tests_bar.shown")
    class _Back(_WithQt):
        depth: int = len(tmp_path.parts)

    back = _Back(level=5)
    back.render(RendererType.WEB)
    back.folder = tmp_path / "other"
    assert isinstance(back.renderer, WebRenderer)
    html = back.renderer.to_html()
    for name in ("level", "depth"):
        assert _find(html, f"{back.renderer.widget_id}-field-{name}") is not None
    assert str(tmp_path) not in html

    # unless it declares one again
    @cui.define_view(renderer_key="tests_bar.shown")
    class _Declared(_WithQt):
        folder: Path = tmp_path

    declared = _Declared()
    declared.render(RendererType.WEB)
    assert isinstance(declared.renderer, WebRenderer)
    html = declared.renderer.to_html()
    assert _find(html, f"{declared.renderer.widget_id}-field-folder") is not None

    # a field for the Qt widget changes on the web too, where nothing shows it
    @cui.define_view(renderer_key="tests_bar.qt")
    class _MoreForQt(_WithQt):
        other: Path = tmp_path

    more = _MoreForQt()
    more.render(RendererType.WEB)
    more.other = tmp_path / "other"
    assert isinstance(more.renderer, WebRenderer)
    assert str(tmp_path) not in more.renderer.to_html()

    # another view with the same key and class, which subclasses none of them, shows too
    @cui.define_view(renderer_key="tests_bar.qt", qt="tests.angle_qt:QtAngle")
    class _Unrelated(cui.View):
        folder: Path = tmp_path

    unrelated = _Unrelated()
    unrelated.render(RendererType.WEB)
    assert isinstance(unrelated.renderer, WebRenderer)
    assert unrelated.renderer.to_html() != ""


def test_a_setting_that_the_script_doesn_t_get_changes_nothing_on_the_page() -> None:
    main_view = KnobFormMainView()
    main_view.render(RendererType.WEB)
    with collect_dirty() as dirty:
        main_view.gain.is_filled = False
        main_view.form.angle.is_filled = False
    assert dirty == {}


def test_a_number_too_large_for_the_replaced_field_s_limits_is_refused() -> None:
    main_view = KnobFormMainView()
    main_view.render(RendererType.WEB)
    row = main_view.form.angle
    field = _row_field(row)
    html = handle_event(field, "input", {"field": "value", "value": "9" * 400})
    assert row.value == 45
    assert _element(html, f"{field.widget_id}-field-value").attributes["value"] == "45"


def test_the_server_s_folders_of_a_field_that_a_script_replaces_stay_on_the_server(
    tmp_path: Path,
) -> None:
    (tmp_path / "path.js").write_text("", encoding="utf-8")
    widget = cui.WebWidget(folder=tmp_path, script="path.js")

    @cui.define_view(renderer_key="tests_path.path", web=widget)
    class _PathView(cui.FormFilePathInputView):
        # declared again: the script gets it
        extensions: dict[str, tuple[str, ...]] = attrs.field(factory=dict)

    row = _PathView(server_roots=(tmp_path,))
    row.render(RendererType.WEB)
    html = _row_field(row).to_html()
    assert str(tmp_path) not in html
    assert _find(html, f"{_row_field(row).widget_id}-field-extensions") is not None


class _KnobApp(WebApplication[KnobMainView]):
    def __init__(self) -> None:
        super().__init__(build_main_view=KnobMainView)
        self.session_views: list[KnobMainView] = []

    @override
    def setup_session(self, main_view: KnobMainView) -> None:
        self.session_views.append(main_view)


@pytest.fixture
def app() -> _KnobApp:
    return _KnobApp()


@pytest.fixture
def knob_client(app: _KnobApp) -> Iterator[TestClient]:
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        yield client


def test_a_post_changes_the_view_and_a_wrong_or_disabled_one_doesn_t(
    app: _KnobApp, knob_client: TestClient
) -> None:
    (main_view,) = app.session_views
    knob: KnobView = main_view.knob
    address = f"/_composeui/widget/{_widget_id(knob.renderer)}"
    form = {"event": "input", "field": "value"}

    assert "Turned to 8" in knob_client.post(address, data={**form, "value": "8"}).text
    refused = knob_client.post(address, data={**form, "value": '"8"'})
    assert (refused.status_code, refused.text) == (
        400,
        'KnobView.value can\'t hold the value "8"',
    )
    mark = {"event": "emit", "signal": "marked", "value": "8"}
    assert "Marks: 8 at 8;" in knob_client.post(address, data=mark).text
    refused = knob_client.post(address, data={**mark, "value": '"8"'})
    assert (refused.status_code, refused.text) == (
        400,
        'KnobView.marked can\'t emit the value "8"',
    )
    knob.is_enabled = False
    knob_client.post(address, data={**form, "value": "9"})
    knob_client.post(address, data=mark)
    assert (knob.value, main_view.marks.text) == (8, "Marks: 8 at 8;")


def test_the_page_loads_the_script_and_the_files_beside_it(knob_client: TestClient) -> None:
    page = knob_client.get("/").text
    assert f'data-script="{_FILES}knob.js"' in page

    script = knob_client.get(_FILES + "knob.js")
    assert script.headers["content-type"].startswith("text/javascript")
    assert "export function mount" in script.text
    assert knob_client.get(_FILES + "scale.js").status_code == 200
    # the server's folder changes with the app: the browser asks each time, for a short answer
    assert script.headers["cache-control"] == "no-cache"
    # a worker takes the policy of its script: only a file that isn't one gets its own
    assert "default-src 'none'" not in script.headers["content-security-policy"]
    kept = knob_client.get(_FILES + "knob.js", headers={"If-None-Match": script.headers["etag"]})
    assert (kept.status_code, kept.text) == (304, "")


@pytest.mark.parametrize(
    "address",
    [
        _FILES + "missing.js",
        _FILES + "%2e%2e/knob.py",
        _FILES + "%2e%2e/knob_files/knob.js",
        _FILES + "..%5cknob.js",
        "/_composeui/widget-files/tests_knob.other/knob.js",
        "/_composeui/widget-files/label/knob.js",
    ],
)
def test_no_other_file_is_served(knob_client: TestClient, address: str) -> None:
    assert knob_client.get(address).status_code == 404


def test_a_folder_s_secrets_pages_and_links_out_of_it_stay_on_the_server(tmp_path: Path) -> None:
    folder = tmp_path / "files"
    folder.mkdir()
    for name in ("page.js", ".env.js", "page.html", "notes.txt", "drawing.svg"):
        (folder / name).write_text("text", encoding="utf-8")
    (tmp_path / "outside.js").write_text("text", encoding="utf-8")
    (folder / "sub").mkdir()
    with contextlib.suppress(OSError):  # Windows, for a user who can't make one: then missing
        (folder / "link.js").symlink_to(tmp_path / "outside.js")

    @cui.define_view(
        renderer_key="tests_folder.view", web=cui.WebWidget(folder=folder, script="page.js")
    )
    class _FolderView(cui.View):
        pass

    files = "/_composeui/widget-files/tests_folder.view/"
    with _Browser(_KnobApp().create_starlette_app()) as client:
        answers = {
            name: client.get(files + name).status_code
            for name in ("page.js", ".env.js", "page.html", "notes.txt", "link.js", "sub")
        }
        drawing = client.get(files + "drawing.svg")
    assert {name for name, status in answers.items() if status == 200} == {"page.js"}
    # opened on its own, a drawing runs no script
    assert "default-src 'none'" in drawing.headers["content-security-policy"]


@cui.define_view(renderer_key="tests_other.fancy_knob")
class _FancyKnobView(KnobRowView):
    """A package's knob with a renderer of its own on another backend."""


@cui.define_view
class _FancyKnobMainView(cui.MainView):
    knob: _FancyKnobView = cui.child(_FancyKnobView, label="Angle")


def test_a_row_under_a_new_key_shows_with_the_script_of_the_row_that_it_subclasses() -> None:
    app = WebApplication(build_main_view=_FancyKnobMainView)
    with _Browser(app.create_starlette_app()) as client:
        address = "/_composeui/widget-files/tests_other.fancy_knob/knob.js"
        assert f'data-script="{address}"' in client.get("/").text
        assert client.get(address).status_code == 200


_MAP_NEEDS = cui.PageNeeds(images_from=["https://tiles.example.org"], workers=True)


@cui.define_view(
    renderer_key="tests_map.map",
    web=cui.WebWidget(
        folder=Path(__file__).parent.parent / "knob_files", script="knob.js", needs=_MAP_NEEDS
    ),
)
class _MapView(cui.View):
    zoom: int = attrs.field(default=3, metadata={cui.JS_TWO_WAY: True})
    zoom_changed: cui.Signal[int] = attrs.field(factory=cui.Signal)


@cui.define_view
class _MapMainView(cui.MainView):
    map: _MapView = cui.child(_MapView)


class _MapApp(WebApplication[_MapMainView]):
    def __init__(self, needs: cui.PageNeeds) -> None:
        super().__init__(build_main_view=_MapMainView, settings=cui.WebSettings(page_needs=needs))
        self.maps: list[_MapView] = []

    @override
    def setup_session(self, main_view: _MapMainView) -> None:
        self.maps.append(main_view.map)


def _map_page(needs: cui.PageNeeds) -> tuple[str, str, int]:
    """Get the page of the app that agreed to `needs`, its policy, and the zoom once 5 is posted."""
    app = _MapApp(needs)
    with _Browser(app.create_starlette_app()) as client:
        response = client.get("/")
        (shown,) = app.maps
        client.post(
            f"/_composeui/widget/{_widget_id(shown.renderer)}",
            data={"event": "input", "field": "zoom", "value": "5"},
        )
        return response.text, response.headers["content-security-policy"], shown.zoom


def _errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]


def test_a_widget_shows_once_the_app_agrees_to_what_its_script_needs(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.pagefiles._REFUSED", set())

    # a part of it isn't enough
    html, policy, zoom = _map_page(cui.PageNeeds(workers=True, webassembly=True))
    assert "tests_map.map/knob.js" not in html
    assert "This widget can't be shown: the app doesn't allow what it needs." in unescape(html)
    assert "tiles.example.org" not in policy
    assert zoom == 3  # the server takes nothing from a widget that the page doesn't draw
    (message,) = _errors(caplog)
    assert message.startswith("_MapView doesn't show")
    # what the app agreed to before stays in the line to copy
    assert message.endswith(
        "WebSettings: page_needs=cui.PageNeeds("
        "images_from=['https://tiles.example.org'], webassembly=True, workers=True)"
    )
    _map_page(cui.PageNeeds(workers=True, webassembly=True))
    assert _errors(caplog) == [message]  # not at each page

    html, policy, zoom = _map_page(_MAP_NEEDS)
    assert "tests_map.map/knob.js" in html
    assert "img-src 'self' data: https://tiles.example.org;" in policy
    assert zoom == 5


def test_the_page_s_policy_opens_only_to_what_the_app_agreed_to() -> None:
    needs = cui.PageNeeds(
        images_from=["https://i.org"],
        data_from=["wss://d.org"],
        scripts_from=["https://s.org"],
        styles_from=["https://c.org"],
        fonts_from=["https://f.org"],
        frames_from=["https://g.org"],
        webassembly=True,
        eval=True,
        workers=True,
    )
    assert page_policy(needs).split("; ") == [
        "default-src 'self'",
        "script-src 'self' https://s.org 'wasm-unsafe-eval' 'unsafe-eval'",
        "style-src 'self' https://c.org",
        "style-src-attr 'unsafe-inline'",
        "img-src 'self' data: https://i.org",
        "object-src 'none'",
        "connect-src 'self' https://tile.openstreetmap.org wss://d.org",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
        "font-src 'self' https://f.org",
        "frame-src 'self' https://g.org",
        "worker-src 'self' blob:",
    ]
    assert page_policy(cui.PageNeeds()) == (
        "default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline';"
        " img-src 'self' data:; object-src 'none';"
        " connect-src 'self' https://tile.openstreetmap.org; base-uri 'none'; form-action 'self';"
        " frame-ancestors 'none'"
    )


@attrs.frozen
class _History:
    unit: str
    values: Any


@attrs.frozen
class _Sensor:
    name: str
    history: _History


def _last(history: _History) -> str:
    return f"{history.values[-1]} < 9"


_SPARKLINE = cui.WebCell(
    "tests_cells.line",
    folder=Path(__file__).parent.parent / "knob_files",
    script="knob.js",
    needs=cui.PageNeeds(workers=True),
)


@cui.define_view
class _SensorsMainView(cui.MainView):
    sensors: cui.RecordTableView[_Sensor] = cui.child(
        cui.RecordTableView[_Sensor],
        columns=[
            cui.Column("name", "Name", sortable=True),
            cui.Column("history", "History", text=_last, web=_SPARKLINE),
        ],
        records=[
            _Sensor("a", _History("bar", [1.5, float("nan")])),
            _Sensor("b", _History("bar", [2.0, 3.0])),
        ],
    )


def _sensors_page(needs: cui.PageNeeds) -> str:
    settings = cui.WebSettings(page_needs=needs)
    app = WebApplication(build_main_view=_SensorsMainView, settings=settings)
    with _Browser(app.create_starlette_app()) as client:
        html: str = client.get("/").text
        return html


def test_a_cell_that_a_script_draws_holds_its_value_and_its_text() -> None:
    html = unescape(_sensors_page(cui.PageNeeds(workers=True)))

    # a missing measure doesn't stop the page: JSON has no NaN
    assert 'data-value="{"unit":"bar","values":[1.5,null]}">nan < 9</div>' in html
    assert 'data-value="{"unit":"bar","values":[2.0,3.0]}">3.0 < 9</div>' in html
    assert html.count('data-script="/_composeui/widget-files/tests_cells.line/knob.js"') == 2


def test_a_cell_of_a_sorted_table_holds_the_value_of_its_own_row() -> None:
    main_view = _SensorsMainView()
    main_view.sensors.sort_column = 0
    main_view.sensors.sort_descending = True
    settings = cui.WebSettings(page_needs=cui.PageNeeds(workers=True))
    app = WebApplication(build_main_view=lambda: main_view, settings=settings)
    with _Browser(app.create_starlette_app()) as client:
        html = unescape(client.get("/").text)
    assert html.index('[2.0,3.0]}">3.0') < html.index('[1.5,null]}">nan')


def test_a_cell_s_script_gets_numpy_s_values() -> None:
    """Records often come from a frame, whose cells hold NumPy's numbers and arrays."""
    np = pytest.importorskip("numpy")
    assert value_json(np.int64(3)) == "3"
    assert value_json({np.int64(1): 2}) == '{"1":2}'
    assert value_json({10, 9}) == "[10,9]"
    assert value_json({"values": np.array([1.5, np.nan])}) == '{"values":[1.5,null]}'
    with pytest.raises(TypeError, match="bytes is not JSON serializable"):
        value_json({"values": b"1"})


def test_a_cell_shows_its_text_until_the_app_agrees_to_what_its_script_needs(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore.pagefiles._REFUSED", set())

    html = _sensors_page(cui.PageNeeds())
    assert "data-web-cell" not in html
    assert "3.0 &lt; 9</td>" in html
    (message,) = _errors(caplog)
    assert message.startswith("The WebCell 'tests_cells.line' doesn't show")


@attrs.frozen
class _Note:
    name: str
    score: int
    total: int = 0


@cui.define_view
class _NotesMainView(cui.MainView):
    notes: cui.RecordTableView[_Note] = cui.child(
        cui.RecordTableView[_Note],
        columns=[
            cui.Column("name", "Name", sortable=True),
            cui.Column(
                "score",
                "Note",
                editable=True,
                web=cui.WebCell(
                    "tests_cells.note",
                    folder=Path(__file__).parent.parent / "knob_files",
                    script="knob.js",
                ),
            ),
            cui.Column("total", "Total"),
        ],
        records=[_Note("a", 1), _Note("b", 2), _Note("c", 2)],
    )


@pytest.fixture
def notes() -> Iterator[tuple[_NotesMainView, _Browser]]:
    main_view = _NotesMainView()
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        yield main_view, client


def _note_fields(html: str) -> list[_Element]:
    """Get the fields that hold the notes, in the order shown."""
    return [
        _element(html, field_id) for field_id in re.findall(r'id="(cui[^"]*-set-1-[^"]*)"', html)
    ]


def _values(html: str) -> list[str | None]:
    return [field.attributes["value"] for field in _note_fields(html)]


def _set_note(client: _Browser, field: _Element, value: str) -> httpx.Response:
    """Post `value` as the page does from a field that it shows."""
    names: dict[str, str] = json.loads(field.attributes["hx-vals"] or "")
    response: httpx.Response = client.post(
        field.attributes["hx-post"] or "", data={"event": "input", "value": value, **names}
    )
    return response


def test_a_value_that_a_script_sets_edits_the_record_shown_there(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    edited: list[tuple[int, int, str]] = []
    changed: list[tuple[_Note, _Note]] = []
    applied: list[int] = []
    main_view.notes.cell_edited.connect(
        lambda row, column, text: edited.append((row, column, text))
    )
    main_view.notes.record_edited.connect(lambda old, new: changed.append((old, new)))
    main_view.notes.cell_edit_applied.connect(lambda row, _column, _text: applied.append(row))
    fields = _note_fields(client.get("/").text)
    assert [field.attributes["value"] for field in fields] == ["1", "2", "2"]
    # the rows change between the page and the click: the value goes to the record clicked
    main_view.notes.records = [_Note("new", 0), *main_view.notes.records]
    main_view.notes.sort_by(0)

    answer = _set_note(client, fields[1], "4").text

    assert [note.score for note in main_view.notes.records] == [0, 1, 4, 2]
    assert edited == [(2, 1, "4")]
    assert changed == [(_Note("b", 2), _Note("b", 4))]
    assert applied == [2]
    assert _values(answer) == ["1", "4", "2", "0"]  # sorted by name
    # the same value again, as after an answer that the network lost, edits nothing
    assert _set_note(client, fields[1], "4").status_code == 200
    assert len(edited) == 1


def test_a_record_keeps_its_cell_as_its_other_cells_follow_the_edit(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes

    def total(row: int, _column: int, text: str) -> None:
        records = list(main_view.notes.records)
        records[row] = attrs.evolve(records[row], score=int(text), total=10 * int(text))
        main_view.notes.records = records

    main_view.notes.cell_edited.connect(total)
    before = _note_fields(client.get("/").text)

    for value in ("4", "5"):
        after = _note_fields(_set_note(client, before[1], value).text)
        assert [field.attributes["id"] for field in after] == [
            field.attributes["id"] for field in before
        ]
    assert main_view.notes.records[1] == _Note("b", 5, 50)


@cui.define_view
class _KeyedTable(cui.RecordTableView[_Note]):
    @override
    def detail_key(self, record: _Note) -> str:
        return record.name


@cui.define_view
class _KeyedMainView(cui.MainView):
    notes: _KeyedTable = cui.child(
        _KeyedTable, columns=_NotesMainView().notes.columns, records=[_Note("a", 1)]
    )


def test_the_key_of_a_record_names_its_cell_whatever_else_changes() -> None:
    main_view = _KeyedMainView()
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        (before,) = _note_fields(client.get("/").text)
        main_view.notes.records = [_Note("b", 2), _Note("a", 1, 9)]
        _set_note(client, before, "3")
    assert main_view.notes.records == [_Note("b", 2), _Note("a", 3, 9)]


def test_records_that_look_alike_each_have_their_own_cell(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    first, second = _Note("a", 1), _Note("a", 2)
    main_view.notes.records = [first, second]
    fields = _note_fields(client.get("/").text)

    # they move, then one goes and another comes: each value goes to its own record
    main_view.notes.records = [second, first]
    _set_note(client, fields[1], "5")
    assert main_view.notes.records == [_Note("a", 5), _Note("a", 1)]
    main_view.notes.records = [_Note("a", 7), main_view.notes.records[0]]
    _set_note(client, fields[0], "3")
    assert main_view.notes.records == [_Note("a", 7), _Note("a", 5)]
    _set_note(client, fields[1], "4")
    assert main_view.notes.records == [_Note("a", 7), _Note("a", 4)]


def test_a_value_goes_to_no_record_when_nothing_tells_which_one_the_user_sees(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    """The app reads its records again: new objects, without a key, that look alike."""
    main_view, client = notes
    main_view.notes.records = [_Note("a", 1), _Note("a", 2)]
    fields = _note_fields(client.get("/").text)

    main_view.notes.records = [_Note("a", 1), _Note("a", 2)]
    _set_note(client, fields[1], "5")
    assert main_view.notes.records == [_Note("a", 1), _Note("a", 5)]

    for records in ([_Note("a", 5), _Note("a", 1)], [_Note("a", 5)]):
        main_view.notes.records = list(records)
        _set_note(client, fields[0], "3")
        _set_note(client, fields[1], "3")
        assert main_view.notes.records == records

    (field,) = _note_fields(client.get("/").text)
    records = [_Note("a", 7), _Note("a", 5)]
    main_view.notes.records = list(records)
    _set_note(client, field, "3")
    assert main_view.notes.records == records


def test_one_object_shown_several_times_is_as_many_rows(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    note = _Note("a", 1)
    main_view.notes.records = [note, note, note]
    fields = _note_fields(client.get("/").text)
    assert len({field.attributes["id"] for field in fields}) == 3

    _set_note(client, fields[1], "5")
    _set_note(client, fields[2], "7")

    assert main_view.notes.records == [_Note("a", 1), _Note("a", 5), _Note("a", 7)]


def test_a_new_record_never_takes_the_cell_of_one_that_moved_or_is_gone(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    first, second = _Note("a", 1), _Note("a", 1)
    main_view.notes.records = [first, second]
    gone, stays = _note_fields(client.get("/").text)
    main_view.notes.records = [_Note("a", 1), second]

    _set_note(client, gone, "5")
    assert main_view.notes.records == [_Note("a", 1), _Note("a", 1)]
    _set_note(client, stays, "5")
    assert main_view.notes.records == [_Note("a", 1), _Note("a", 5)]


def test_a_value_whose_callback_failed_leaves_the_cell(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes

    def fail(_old: _Note, _new: _Note) -> None:
        message = "Locked"
        raise RuntimeError(message)

    main_view.notes.record_edited.connect(fail)
    fields = _note_fields(client.get("/").text)
    with pytest.raises(RuntimeError, match="Locked"):
        _set_note(client, fields[0], "4")
    main_view.notes.record_edited.disconnect()

    # the next answer puts the record's value back in the page
    assert _values(_set_note(client, fields[1], "5").text) == ["1", "5", "2"]


def test_a_value_goes_to_no_record_once_the_app_answers_with_its_own(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    field = _note_fields(client.get("/").text)[0]

    def answer() -> None:
        main_view.notes.records = [_Note("w", 6)]

    main_view.notes.cell_edited.connect(answer)
    assert _values(_set_note(client, field, "4").text) == ["6"]
    _set_note(client, field, "5")

    assert main_view.notes.records == [_Note("w", 6)]


def test_a_record_that_the_app_moves_as_the_user_edits_it_keeps_its_cell(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    main_view.notes.records = [_Note("a", 1), _Note("a", 2)]
    dragged = _note_fields(client.get("/").text)[0]

    def swap(_old: _Note, new: _Note) -> None:
        main_view.notes.records = [
            new if note.score == 1 else note for note in reversed(main_view.notes.records)
        ]

    main_view.notes.record_edited.connect(swap)
    _set_note(client, dragged, "4")
    assert main_view.notes.records == [_Note("a", 2), _Note("a", 4)]
    main_view.notes.record_edited.disconnect()

    _set_note(client, dragged, "5")

    assert main_view.notes.records == [_Note("a", 2), _Note("a", 5)]


def _drawn_rows(html: str) -> int:
    return len(re.findall(r'<tr id="[^"]*-row-', html))


def test_a_value_draws_only_its_row_again(notes: tuple[_NotesMainView, _Browser]) -> None:
    main_view, client = notes
    activated: list[int] = []
    main_view.notes.row_activated.connect(activated.append)
    page = client.get("/").text
    fields = _note_fields(page)
    version = _element(page, f"{_widget_id(main_view.notes.renderer)}-body").attributes[
        "data-version"
    ]

    answer = _set_note(client, fields[1], "4").text

    assert _drawn_rows(answer) == 1
    assert _values(answer) == ["4"]
    # the rows that the page kept still act
    client.post(
        fields[0].attributes["hx-post"] or "",
        data={"event": "activate_row", "row": "0", "version": version or ""},
    )
    assert activated == [0]


def test_a_value_draws_the_rows_that_follow_it(notes: tuple[_NotesMainView, _Browser]) -> None:
    main_view, client = notes
    table = main_view.notes
    name, score, total = table.columns
    colored = attrs.evolve(total, field="score", color_scale=cui.ColorScale.sequential())
    table.columns = [name, score, colored]
    fields = _note_fields(client.get("/").text)

    assert _drawn_rows(_set_note(client, fields[1], "9").text) == 3  # the scale's top moves
    assert _drawn_rows(_set_note(client, fields[1], "2").text) == 3
    table.columns = [name, attrs.evolve(score, sortable=True), total]
    table.sort_by(1)
    answer = _set_note(client, _note_fields(client.get("/").text)[0], "7").text
    assert _values(answer) == ["2", "2", "7"]


@cui.define_view
class _DetailedTable(cui.RecordTableView[_Note]):
    """A table whose notes over 5 have a detail."""

    @override
    def detail_key(self, record: _Note) -> str:
        return record.name

    @override
    def has_detail(self, record: _Note) -> bool:
        return record.score > 5

    @override
    def build_detail(self, record: _Note) -> cui.View:
        return cui.LabelView(text=f"Detail of {record.name}: {record.score}")


@cui.define_view
class _DetailedMainView(cui.MainView):
    notes: _DetailedTable = cui.child(
        _DetailedTable,
        columns=_NotesMainView().notes.columns,
        records=[_Note("a", 1), _Note("b", 2)],
    )


def test_a_value_that_gives_its_row_a_detail_draws_the_detail_s_button() -> None:
    main_view = _DetailedMainView()
    app = WebApplication(build_main_view=lambda: main_view)
    with _Browser(app.create_starlette_app()) as client:
        field = _note_fields(client.get("/").text)[0]
        rows = [_drawn_rows(_set_note(client, field, value).text) for value in ("4", "9", "8")]
        assert "Show the details" in client.get("/").text
        main_view.notes.toggle_detail(0)
        assert "Detail of a: 8" in client.get("/").text
        assert "Detail of a: 7" in _set_note(client, field, "7").text
        assert "Detail of a" not in _set_note(client, field, "1").text
    assert rows == [1, 2, 1]  # each row starts with a cell for the button


def test_a_record_never_takes_the_cell_of_one_that_is_gone(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    main_view, client = notes
    records = main_view.notes.records
    field = _note_fields(client.get("/").text)[0]
    for shown in (records[1:], records):
        main_view.notes.records = shown
        client.get("/")

    _set_note(client, field, "4")

    assert main_view.notes.records == records


def test_a_record_that_an_edit_makes_look_like_another_keeps_its_own_cell(
    notes: tuple[_NotesMainView, _Browser],
) -> None:
    """A drag goes on with the field that the page has: it must not reach the other record."""
    main_view, client = notes
    main_view.notes.records = [_Note("a", 1, 0), _Note("a", 9, 1)]

    def follow(row: int) -> None:
        records = list(main_view.notes.records)
        records[row] = attrs.evolve(records[row], total=0)
        main_view.notes.records = records

    dragged = _note_fields(client.get("/").text)[1]
    main_view.notes.cell_edit_applied.connect(follow)
    _set_note(client, dragged, "2")
    client.get("/")
    _set_note(client, dragged, "4")

    assert main_view.notes.records == [_Note("a", 1, 0), _Note("a", 4, 0)]


@pytest.mark.parametrize(
    "value",
    ["2.5", "true", '"4"', "null", "[", pytest.param("[" * 100_000, id="nested too deep")],
)
def test_a_value_that_isn_t_the_field_s_type_is_refused(
    notes: tuple[_NotesMainView, _Browser], value: str
) -> None:
    main_view, client = notes
    fields = _note_fields(client.get("/").text)

    answer = _set_note(client, fields[0], value)

    assert answer.status_code == 400
    assert "'Note' can't hold the value" in answer.text
    assert main_view.notes.records[0] == _Note("a", 1)


def _disable_cell(table: cui.RecordTableView[_Note]) -> None:
    table.cell_styles = {(0, 1): cui.CellStyle(is_enabled=False)}


def _disable_table(table: cui.RecordTableView[_Note]) -> None:
    table.is_enabled = False


def _remove_record(table: cui.RecordTableView[_Note]) -> None:
    table.records = table.records[1:]


def _filter_out(table: cui.RecordTableView[_Note]) -> None:
    table.search = "b"


def _fix_column(table: cui.RecordTableView[_Note]) -> None:
    table.columns = [attrs.evolve(column, editable=False) for column in table.columns]


@pytest.mark.parametrize(
    "change", [_disable_cell, _disable_table, _remove_record, _filter_out, _fix_column]
)
def test_a_cell_that_the_user_can_t_change_any_more_refuses_the_value(
    notes: tuple[_NotesMainView, _Browser], change: Callable[[cui.RecordTableView[_Note]], None]
) -> None:
    """A page still shows the cell as it was: its post comes after the change."""
    main_view, client = notes
    fields = _note_fields(client.get("/").text)
    change(main_view.notes)
    records = main_view.notes.records

    _set_note(client, fields[0], "4")

    assert main_view.notes.records == records


def test_a_disabled_cell_s_field_takes_no_value(notes: tuple[_NotesMainView, _Browser]) -> None:
    main_view, client = notes
    _disable_cell(main_view.notes)
    html = client.get("/").text
    assert ["disabled" in field.attributes for field in _note_fields(html)] == [True, False, False]
    assert html.count("data-own-events") == 2


_BOARD = cui.WebWidget(folder=Path(__file__).parent.parent / "knob_files", script="knob.js")


@cui.define_view(renderer_key="tests_board.shelf", web=_BOARD)
class _Shelf(cui.VerticalView):
    note: cui.InputView = cui.child(cui.InputView)
    knob: KnobView = cui.child(KnobView)


@cui.define_view
class _Drafts(cui.VerticalView):
    approve: cui.ButtonView = cui.child(cui.ButtonView, text="kept on the server")


@cui.define_view(renderer_key="tests_board.board", web=_BOARD)
class _Board(cui.VerticalView):
    title: str = "Board"
    first: cui.ButtonView = cui.child(cui.ButtonView)
    dialog: cui.OkCancelDialogView = cui.child(cui.OkCancelDialogView)
    name: cui.FormInputView = cui.child(cui.FormInputView, label="Name")
    shelf: _Shelf = cui.child(_Shelf)
    _drafts: _Drafts = cui.child(_Drafts)


@cui.define_view
class _LongBoard(_Board):
    """A board to which an app adds a view and data."""

    last: cui.LabelView = cui.child(cui.LabelView, text="added")
    path: str = "/srv/data"


def _places(markup: str) -> list[str]:
    return re.findall(r'data-cui-view="(\w+)"', markup)


def test_the_script_gets_each_view_drawn_in_a_place_of_its_own() -> None:
    board = _LongBoard()
    board.render(RendererType.WEB)
    html = _renderer(board).to_html()
    # not the dialog, which the page draws at its end; the view that a subclass adds, not its data
    assert _places(html) == ["first", "name", "shelf", "note", "knob", "last"]
    assert ">Name<" in html
    assert "kept on the server" not in html
    assert "/srv/data" not in html
    assert set(_sent(html, board)) == {"", "title"}

    with collect_dirty() as dirty:
        board.last.text = "changed"
        board._drafts.approve.text = "changed"  # noqa: SLF001 (a private field of the test's view)
    answer = render_dirty(dirty)
    assert re.findall(r'data-cui="(\w+)"', answer) == ["label"]  # not the private one

    # a crafted post can name it, but nobody can click what the page doesn't show
    assert not _takes_events(board._drafts.approve)  # noqa: SLF001 (as above)
    assert _takes_events(board.first)
    board.dialog.is_visible = True  # the page draws it, but not in a place of the widget
    assert _takes_events(board.dialog)


def test_the_views_of_a_disabled_widget_are_swapped_in_their_places() -> None:
    """The widget itself stays in the page, with what its script drew around them."""
    board = _Board()
    board.render(RendererType.WEB)
    with collect_dirty() as dirty:
        board.is_enabled = False
    answer = render_dirty(dirty)
    assert "data-web-widget" not in answer
    for view in (board.first, board.shelf.note):
        assert "disabled" in _element(answer, _widget_id(view.renderer)).attributes
    knob = _renderer(board.shelf.knob)
    assert "disabled" in _element(answer, f"{knob.widget_id}-field-value").attributes
    assert not knob.takes_events

    board.is_enabled = True
    with collect_dirty() as dirty:
        board.is_visible = False
    field = _element(render_dirty(dirty), f"{knob.widget_id}-field-value")
    assert "disabled" in field.attributes


def test_a_widget_that_the_app_didn_t_agree_to_shows_none_of_its_views(tmp_path: Path) -> None:
    (tmp_path / "board.js").write_text("", encoding="utf-8")
    needs = cui.PageNeeds(eval=True)

    @cui.define_view(
        renderer_key="tests_board.needy",
        web=cui.WebWidget(folder=tmp_path, script="board.js", needs=needs),
    )
    class _Needy(cui.VerticalView):
        note: cui.LabelView = cui.child(cui.LabelView)

    board = _Needy()
    board.render(RendererType.WEB)
    assert _places(_renderer(board).to_html()) == []
    with collect_dirty() as dirty:
        board.note.text = "changed"
    assert render_dirty(dirty) == ""


@cui.define_view(renderer_key="tests_board.row", web=_BOARD)
class _HoldingRow(cui.FormRowView):
    note: cui.LabelView = cui.child(cui.LabelView)


@cui.define_view(renderer_key="tests_board.list", web=_BOARD)
class _HoldingList(cui.View):
    notes: tuple[cui.LabelView, ...] = attrs.field(factory=lambda: (cui.LabelView(),))

    @property
    @override
    def children_views(self) -> list[cui.View]:
        return [*super().children_views, *self.notes]


@cui.define_view(renderer_key="tests_board.views", web=_BOARD)
class _ViewsField(cui.View):
    views: int = 0


@cui.define_view(renderer_key="tests_board.tabs", web=_BOARD)
class _HoldingTabs(cui.TabView):
    first: cui.TabPage = cui.child(cui.TabPage, title="First")


@cui.define_view(renderer_key="tests_board.untyped", web=_BOARD)
class _HoldingUntyped(cui.View):
    note: Any = cui.child(cui.LabelView)


@cui.define_view(renderer_key="tests_board.later", web=_BOARD)
class _Later(cui.View):
    note: Optional[cui.LabelView] = None


_NoteT = TypeVar("_NoteT", bound=cui.View)
_ConstrainedT = TypeVar("_ConstrainedT", cui.LabelView, cui.ButtonView)


@cui.define_view(renderer_key="tests_board.tab", web=_BOARD)
class _DrawnTab(cui.TabPage):
    text: str = "drawn by a script"


@cui.define_view(renderer_key="tests_board.generic", web=_BOARD)
class _Generic(cui.VerticalView, Generic[_NoteT, _ConstrainedT]):
    note: _NoteT = attrs.field()
    other: Optional[_ConstrainedT] = None
    marked: Annotated[cui.LabelView, "a mark"] = cui.child(cui.LabelView)
    tab: _DrawnTab = cui.child(_DrawnTab)


def test_the_script_gets_a_view_of_a_type_variable_and_a_tab_with_a_script_of_its_own() -> None:
    board = _Generic(note=cui.LabelView(), other=cui.ButtonView())
    board.render(RendererType.WEB)
    assert _places(_renderer(board).to_html()) == ["note", "other", "marked", "tab"]
    board.is_enabled = False  # such as while a job runs


def test_a_view_given_after_the_first_drawing_is_refused_not_sent_as_data() -> None:
    later = _Later()
    later.render(RendererType.WEB)
    assert 'data-field="note"' not in _renderer(later).to_html()
    with pytest.raises(MissingRefreshAttributeFunctionError, match="note can't change"):
        later.note = cui.LabelView()


def test_views_that_the_script_can_t_get_say_so() -> None:
    with pytest.raises(TypeError, match="_HoldingRow holds views: the script of a form row"):
        _HoldingRow().render(RendererType.WEB)
    with pytest.raises(TypeError, match="_HoldingTabs holds a TabPage"):
        _HoldingTabs().render(RendererType.WEB)
    with pytest.raises(TypeError, match=r"_HoldingUntyped holds views .* isn't typed with a view"):
        _HoldingUntyped().render(RendererType.WEB)
    with pytest.raises(TypeError, match="_HoldingList holds views in a list"):
        _HoldingList().render(RendererType.WEB)
    with pytest.raises(TypeError, match=r"_ViewsField\.views: the page gives the script its own"):
        _ViewsField().render(RendererType.WEB)
