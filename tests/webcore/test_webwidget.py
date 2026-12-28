"""Tests of the web renderer of a view that a script draws, and of the script's files."""

from __future__ import annotations

import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

import contextlib
import json
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import attrs
from typing_extensions import override

import composeui as cui
from composeui.core._views.base import view_fields
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.webcore._renderers.forms import WebFormLabelRenderer
from composeui.webcore._renderers.webwidget import (
    RefusedValueError,
    WebWidgetRenderer,
    cell_json,
)
from composeui.webcore.changes import collect_dirty
from composeui.webcore.headers import page_policy
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import handle_event, render_dirty
from tests.knob import KnobFormMainView, KnobMainView, KnobRowView, KnobView
from tests.webcore.support import _Browser, _element, _find, _swapped, _widget_id

if TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.testclient import TestClient

_FILES = "/_composeui/widget-files/tests_knob.knob/"


def _renderer(view: cui.View) -> WebWidgetRenderer:
    assert isinstance(view.renderer, WebWidgetRenderer)
    return view.renderer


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
        ratio: float = float("nan")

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
    with pytest.raises(TypeError, match="_BoxView holds views"):
        _BoxView().render(RendererType.WEB)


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


def test_a_setting_declared_again_by_a_class_with_a_script_reaches_the_scripts_below(
    tmp_path: Path,
) -> None:
    """Also past a class without a script, whose own declaration keeps it on the server."""
    (tmp_path / "bar.js").write_text("", encoding="utf-8")
    widget = cui.WebWidget(folder=tmp_path, script="bar.js")

    @cui.define_view(renderer_key="tests_bar.first", web=widget)
    class _First(cui.FormFilePathInputView):
        extensions: dict[str, tuple[str, ...]] = attrs.field(factory=dict)

    @cui.define_view(renderer_key="tests_bar.plain")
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
    knob.is_enabled = False
    knob_client.post(address, data={**form, "value": "9"})
    assert knob.value == 8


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
    monkeypatch.setattr("composeui.webcore._renderers.webwidget._REFUSED", set())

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
    assert cell_json(np.int64(3)) == "3"
    assert cell_json({"values": np.array([1.5, np.nan])}) == '{"values":[1.5,null]}'
    with pytest.raises(TypeError, match="set is not JSON serializable"):
        cell_json({"values": {1}})


def test_a_cell_shows_its_text_until_the_app_agrees_to_what_its_script_needs(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("composeui.webcore._renderers.webwidget._REFUSED", set())

    html = _sensors_page(cui.PageNeeds())
    assert "data-web-cell" not in html
    assert "3.0 &lt; 9</td>" in html
    (message,) = _errors(caplog)
    assert message.startswith("The WebCell 'tests_cells.line' doesn't show")
