"""Tests of the web text, number and date inputs."""

from __future__ import annotations

import datetime
import re
import sys

import attrs
import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from typing import TYPE_CHECKING, Any, Optional

from composeui.core._views.inputs import MAX_HIGHLIGHT_SIZE
from composeui.core.registry import RendererType
from composeui.core.view import (
    ButtonView,
    DateInputView,
    DateRangeInputView,
    ExpanderView,
    FilePathInputView,
    FloatInputView,
    FormIntInputView,
    FormView,
    InputView,
    IntInputView,
    MainView,
    ParsedInputView,
    TextAreaView,
    TextEditorView,
    View,
    child,
    define_view,
)
from composeui.webcore._renderers.forms import WebFormLabelRenderer
from composeui.webcore._renderers.inputs import WebFloatInputRenderer
from composeui.webcore.changes import collect_dirty
from composeui.webcore.session import WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    handle_event,
    render_dirty,
)
from tests.bookings import BookingMainView
from tests.deck import DECK_HEIGHT, EXPORT, DeckMainView, SizedDeckMainView
from tests.hours import HoursMainView
from tests.leftpages import LeftPagesMainView
from tests.memory import MemoryMainView, memory_mb, memory_text
from tests.passwords import ServerMainView
from tests.ranges import FIRST_DAY, LAST_DAY, RangesMainView
from tests.webcore.support import (
    _Browser,
    _count,
    _element,
    _field_id,
    _find,
    _part,
    _RowsMainView,
    _show_pages,
    _swapped,
    _widget_id,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from starlette.testclient import TestClient

    from tests.hello import HelloMainView
    from tests.pipeform import PipeMainView


def test_age_is_validated_and_summarised(main_view: HelloMainView, client: TestClient) -> None:
    age_id = _field_id(main_view.form.age)

    body = client.post(f"/_composeui/widget/{age_id}", data={"value": "-3", "event": "input"}).text

    assert main_view.form.age.value == -3.0
    assert "An age can&#39;t be negative" in body

    # another error of the same type: only the message changes, and it must still show
    body = client.post(f"/_composeui/widget/{age_id}", data={"value": "4.5", "event": "input"}).text

    log_id = _widget_id(_part(main_view.form.age, "log"))
    assert _swapped(body, log_id).text == "An age is a whole number of years"

    client.post(f"/_composeui/widget/{age_id}", data={"value": "41", "event": "input"})

    assert main_view.form.age.log_message == ""
    assert main_view.summary.text == "Nobody is 41 years old."


def test_leaving_the_age_field_with_unparsable_text_keeps_it_and_says_why(
    main_view: HelloMainView, client: TestClient
) -> None:
    age_id = _field_id(main_view.form.age)
    finished = _count(main_view.form.age.editing_finished)
    client.post(f"/_composeui/widget/{age_id}", data={"value": "4", "event": "input"})
    client.post(f"/_composeui/widget/{age_id}", data={"value": "4a", "event": "input"})

    body = client.post(f"/_composeui/widget/{age_id}", data={"value": "4a", "event": "change"}).text

    assert main_view.form.age.value is None
    assert _find(body, age_id) is None  # never swapped back: the user fixes the text
    log_id = _widget_id(_part(main_view.form.age, "log"))
    assert _swapped(body, log_id).text == "Not a number"
    assert finished == [None]


def test_change_event_applies_the_text_and_finishes_editing_once(
    main_view: HelloMainView, client: TestClient
) -> None:
    greeting = main_view.form.name
    finished: list[None] = []
    edited: list[str] = []
    greeting.editing_finished.connect(lambda: finished.append(None))

    greeting.text_edited.connect(edited.append)
    input_id = _field_id(greeting)

    # a `change` can overtake an `input` not posted yet, which carries the same value
    client.post(f"/_composeui/widget/{input_id}", data={"value": "Ann", "event": "change"})
    client.post(f"/_composeui/widget/{input_id}", data={"value": "Ann", "event": "input"})

    assert greeting.text == "Ann"
    assert edited == ["Ann"]
    assert len(finished) == 1


def test_float_input_has_no_value_for_transient_text(rows: _RowsMainView) -> None:
    field = _part(rows.length, "field")

    handle_event(field, "input", {"value": "-"})
    assert rows.length.value is None

    handle_event(field, "input", {"value": "-5.5"})
    assert rows.length.value == -5.5

    handle_event(field, "input", {"value": ""})
    assert rows.length.value is None


def test_a_number_typed_with_a_comma_then_left_is_one_edit(rows: _RowsMainView) -> None:
    field = _part(rows.length, "field")
    seen: list[str] = []
    rows.length.text_edited.connect(seen.append)
    rows.length.editing_finished.connect(lambda: seen.append("finished"))

    handle_event(field, "input", {"value": "1,234"})
    assert 'value="1,234"' in field.to_html()  # a view around it swapped: as typed
    rows.length.decimals = 2
    # the page's script writes the point once the field is left
    assert field.widget_id not in handle_event(field, "change", {"value": "1.234"})

    assert seen == ["1,234", "finished"]
    assert 'value="1.234"' in field.to_html()  # every decimal typed
    handle_event(field, "input", {"value": "1,234"})
    assert seen == ["1,234", "finished", "1,234"]  # typed again: a new edit


def test_change_after_input_finishes_editing_without_re_emitting(rows: _RowsMainView) -> None:
    field = _part(rows.length, "field")
    edited: list[str] = []
    finished: list[None] = []

    def on_finished() -> None:
        finished.append(None)

    rows.length.text_edited.connect(edited.append)
    rows.length.editing_finished.connect(on_finished)

    handle_event(field, "input", {"value": "3"})
    handle_event(field, "change", {"value": "3"})

    assert rows.length.value == 3.0
    assert edited == ["3"]
    assert len(finished) == 1


def test_a_server_side_value_wins_over_the_last_typed_text(rows: _RowsMainView) -> None:
    field = _part(rows.length, "field")
    assert isinstance(field, WebFloatInputRenderer)
    edited: list[str] = []

    rows.length.text_edited.connect(edited.append)
    handle_event(field, "input", {"value": "-"})

    with collect_dirty() as dirty:
        rows.length.value = 7.0

    assert list(dirty) == [field.widget_id]
    assert 'value="7.0"' in field.to_html()
    # "-" again is a new edit against the server's 7.0, not a duplicate post
    handle_event(field, "input", {"value": "-"})
    assert edited == ["-", "-"]


def test_float_input_renders_a_decimal_text_field(rows: _RowsMainView) -> None:
    field = _part(rows.length, "field")

    attributes = _element(field.to_html(), field.widget_id).attributes

    # text, not `type="number"`: transient "-" must reach the server as typed
    assert attributes["type"] == "text"
    assert attributes["inputmode"] == "decimal"
    # the page marks a text that doesn't match as invalid: not one half typed
    pattern = attributes["pattern"]
    assert pattern is not None
    assert all(re.fullmatch(pattern, text) for text in ("1.5", "1,5", "1,", "-", "2e-"))
    assert re.fullmatch(pattern, "nan") is None
    assert attributes["value"] == "20.0"

    rows.length.decimals = 0
    assert _element(field.to_html(), field.widget_id).attributes["value"] == "20"


def test_a_number_field_s_unit_shows_in_its_frame_its_label_naming_the_field_inside(
    rows: _RowsMainView,
) -> None:
    label, field = _part(rows.length, "label"), _part(rows.length, "field")
    assert isinstance(label, WebFormLabelRenderer)
    field_id, unit_id = f"{field.widget_id}-field", f"{field.widget_id}-unit"
    log_id = _part(rows.length, "log").widget_id
    assert _element(field.to_html(), field.widget_id).tag == "input"  # no unit, no frame

    with collect_dirty() as dirty:
        rows.length.unit = "mm"
    html = render_dirty(dirty)
    frame = _swapped(html, field.widget_id)
    assert (frame.tag, frame.attributes["class"]) == ("div", "input w-full")
    text_box = _element(html, field_id).attributes
    assert (text_box["name"], text_box["value"]) == ("value", "20.0")  # the text, no unit
    # read out after the field's name, before the row's log
    assert text_box["aria-describedby"] == f"{unit_id} {log_id}"
    unit = _element(html, unit_id)
    assert (unit.text, unit.attributes["for"]) == ("mm", field_id)  # a click focuses the field
    assert _element(html, label.text_id).attributes["for"] == field_id
    # named by the row's label alone, though the unit's `<label>` names it too
    assert text_box["aria-labelledby"] == label.text_id

    with collect_dirty() as dirty:
        rows.length.unit = ""
    html = render_dirty(dirty)
    assert _swapped(html, field.widget_id).tag == "input"
    assert _element(html, label.text_id).attributes["for"] == field.widget_id


def test_a_date_input_is_typed_in_the_language_s_format_or_picked_in_the_browser() -> None:
    view = BookingMainView()
    view.render(RendererType.WEB)
    view.set_language("fr")
    arrival = view.form.arrival
    label, field = _part(arrival, "label"), _part(arrival, "field")
    assert isinstance(label, WebFormLabelRenderer)
    changes: list[datetime.date | None] = []
    arrival.value_changed.connect(changes.append)
    texts: list[str] = []
    arrival.text_changed.connect(texts.append)
    arrival.text_edited.connect(lambda text: texts.append(f"typed {text}"))
    date_input = _element(field.to_html(), field.widget_id)
    (text,) = (attributes for tag, attributes in date_input.descendants if tag == "input")
    assert (text["type"], text["value"], text["placeholder"]) == (
        "text",
        "18/10/2026",
        "dd/mm/yyyy",
    )
    assert "data-finished-text" in text  # half typed, it stays in another window
    assert text["aria-labelledby"] == label.text_id
    (button,) = (attributes for tag, attributes in date_input.descendants if tag == "button")
    assert button["aria-label"] == "Choisir une date"
    # the calendar, a popover the button opens, on the date and within the range
    (calendar,) = (
        attributes for tag, attributes in date_input.descendants if tag == "calendar-date"
    )
    assert [calendar[name] for name in ("value", "min", "max")] == [
        "2026-10-18",
        "2026-10-01",
        "2026-12-31",
    ]
    (popover,) = (
        attributes for tag, attributes in date_input.descendants if "popover" in attributes
    )
    assert popover["id"] == button["popovertarget"]
    month_buttons = [a["aria-label"] for tag, a in date_input.descendants if "slot" in a]
    assert month_buttons == ["Mois précédent", "Mois suivant"]

    fragments = handle_event(field, "input", {"value": "25/10/20"})
    assert (arrival.value, changes) == (datetime.date(2026, 10, 18), [])  # not a date yet
    fragments = handle_event(field, "input", {"value": "1/11/2026"})
    assert (arrival.value, changes) == (datetime.date(2026, 11, 1), [datetime.date(2026, 11, 1)])
    assert field.widget_id not in fragments  # never swapped back while typed in
    fragments = handle_event(field, "change", {"value": "1/11/2026"})
    assert len(changes) == 1
    # left: shown as the format writes it, the calendar on the date too
    swapped = _swapped(fragments, field.widget_id)
    assert [a["value"] for tag, a in swapped.descendants if tag in ("input", "calendar-date")] == [
        "01/11/2026",
        "2026-11-01",
    ]

    fragments = handle_event(field, "pick", {"picked": "2026-12-24"})
    assert (arrival.value, changes[-1]) == (datetime.date(2026, 12, 24),) * 2
    assert texts[-1] == "24/12/2026"  # picked, not typed
    handle_event(field, "pick", {"picked": "2026-12-24"})  # the same day: nothing new
    handle_event(field, "pick", {"picked": ""})  # no day picked
    assert (len(changes), texts.count("24/12/2026")) == (2, 1)
    swapped = _swapped(fragments, field.widget_id)
    assert next(a["value"] for tag, a in swapped.descendants if tag == "input") == "24/12/2026"
    handle_event(field, "change", {"value": "31/02/2026"})  # no such day: the text stays
    left = _element(field.to_html(), field.widget_id)
    assert next(a["value"] for tag, a in left.descendants if tag == "input") == "31/02/2026"
    assert (arrival.value, changes[-1]) == (None, None)
    handle_event(field, "change", {"value": ""})
    assert arrival.value is None
    assert len(changes) == 3


def test_int_input_takes_whole_numbers_and_keeps_any_other_text(
    rows: _RowsMainView,
) -> None:
    field = _part(rows.hour, "field")
    attributes = _element(field.to_html(), field.widget_id).attributes
    assert (attributes["type"], attributes["inputmode"]) == ("text", "numeric")
    assert "data-finished-text" in attributes  # half typed, it stays in another window
    assert attributes["value"] == "8"

    handle_event(field, "input", {"value": "-"})
    assert rows.hour.value is None
    handle_event(field, "input", {"value": "15"})
    assert rows.hour.value == 15
    handle_event(field, "change", {"value": "15.5"})

    assert rows.hour.value is None
    assert _element(field.to_html(), field.widget_id).attributes["value"] == "15.5"


def test_a_parsed_field_writes_its_value_again_once_left_or_keeps_text_it_can_t_read() -> None:
    view = MemoryMainView()
    view.render(RendererType.WEB)
    memory = view.form.memory
    field = _part(memory, "field")
    assert _element(field.to_html(), field.widget_id).attributes["value"] == "4096 MB"

    handle_event(field, "input", {"value": "4gb"})
    assert memory.value == 4000
    fragments = handle_event(field, "change", {"value": "4gb"})
    assert _swapped(fragments, field.widget_id).attributes["value"] == "4 GB"

    fragments = handle_event(field, "change", {"value": "4 XB"})
    assert (memory.text, memory.value) == ("4 XB", None)
    # not put back: the user fixes it
    assert _find(fragments, field.widget_id) is None


@define_view
class _TypedSection(ExpanderView):
    count: IntInputView = child(IntInputView, value=8)
    ratio: FloatInputView = child(FloatInputView, value=8.0)
    day: DateInputView = child(DateInputView, value=FIRST_DAY)
    days: DateRangeInputView = child(DateRangeInputView, value=(FIRST_DAY, LAST_DAY))


@define_view
class _TypedSectionMainView(MainView):
    """Fields in a section, whose title each change can bring again with them."""

    section: _TypedSection = child(_TypedSection, title="Section", is_expanded=True)


@pytest.mark.parametrize(
    ("name", "part", "text", "end"),
    [
        ("count", "", "-", {}),
        ("ratio", "", "1", {}),  # the value's own text is "1.0"
        ("day", "-field", "09/1", {}),
        ("days", "-end-field", "09/1", {"end": "1"}),
    ],
)
def test_a_text_half_typed_comes_again_with_the_view_around_its_field_until_the_page_loads(
    name: str, part: str, text: str, end: dict[str, str]
) -> None:
    main_view = _TypedSectionMainView()
    session = WebSession(main_view)
    section = main_view.section
    field_id = _widget_id(getattr(section, name).renderer)
    before = _element(session.page_html(), field_id + part).attributes["value"]
    session.handle_event(field_id, "input", {"value": text, **end})

    with collect_dirty() as dirty:
        section.title = "Renamed"

    assert _element(render_dirty(dirty), field_id + part).attributes["value"] == text
    # a page that loads has no edit under way: nothing would finish it. The "-" gave no value
    shown = {"ratio": "1.0", "count": ""}.get(name, before)
    assert _element(session.page_html(), field_id + part).attributes["value"] == shown


@pytest.mark.parametrize(
    ("build", "is_live"),
    [
        (InputView, True),
        (IntInputView, True),
        (FloatInputView, True),
        (lambda: ParsedInputView(parse=memory_mb, format=memory_text), True),
        # these post a whole text, or read a file system or a half-typed date
        (TextAreaView, False),
        (TextEditorView, False),
        (DateInputView, False),
        (DateRangeInputView, False),
        (FilePathInputView, False),
    ],
)
def test_only_the_fields_of_one_line_of_text_post_each_key_at_once(
    build: Callable[[], View], is_live: bool
) -> None:
    view = build()
    view.render(RendererType.WEB)

    assert isinstance(view.renderer, WebRenderer)
    page = view.renderer.to_html()

    assert "data-typed-text" in page
    assert ("data-live-text" in page) is is_live


def test_a_date_range_swaps_the_end_that_followed_never_the_one_typed_in() -> None:
    view = RangesMainView()
    view.render(RendererType.WEB)
    days = view.days
    field = _part(days, "field")
    changes: list[tuple[datetime.date | None, datetime.date | None]] = []
    days.value_changed.connect(changes.append)
    start_id, end_id = f"{field.widget_id}-start", f"{field.widget_id}-end"
    page = field.to_html()
    assert _element(page, f"{start_id}-field").attributes["value"] == "09/01/2014"
    assert _element(page, f"{end_id}-field").attributes["aria-label"] == "End"

    answer = handle_event(field, "input", {"end": "1", "value": "08/31/2014"})

    august = datetime.date(2014, 8, 31)
    assert (days.value, changes) == ((august, august), [(august, august)])
    _swapped(answer, start_id)
    assert _element(answer, f"{start_id}-field").attributes["value"] == "08/31/2014"
    assert _find(answer, end_id) is None  # the field typed in stays
    answer = handle_event(field, "change", {"end": "1", "value": "8/31/2014"})  # left
    _swapped(answer, end_id)
    assert _element(answer, f"{end_id}-field").attributes["value"] == "08/31/2014"
    handle_event(field, "pick", {"end": "1", "picked": ""})  # no day picked
    handle_event(field, "pick", {"end": "1", "picked": "2014-09-09"})
    handle_event(field, "input", {"end": "0", "value": "09/0"})  # not a date yet
    assert days.value == (august, datetime.date(2014, 9, 9))
    handle_event(field, "input", {"end": "0", "value": ""})  # emptied: open on that side
    handle_event(field, "change", {"end": "0", "value": ""})  # the same text: no change
    assert (days.value, len(changes)) == ((None, datetime.date(2014, 9, 9)), 3)
    with pytest.raises(UnsupportedEventError):
        handle_event(field, "input", {"end": "2", "value": "09/01/2014"})


@define_view
class _TripMainView(MainView):
    days: DateRangeInputView = child(DateRangeInputView, value=(FIRST_DAY, LAST_DAY))
    open_start: ButtonView = child(ButtonView, text="Any day until the first")
    move_end: ButtonView = child(ButtonView, text="Any day until the fifteenth")


def test_a_date_range_set_by_a_callback_comes_swapped_with_the_response() -> None:
    main_view = _TripMainView()
    session = WebSession(main_view)
    days = main_view.days
    changes: list[tuple[datetime.date | None, datetime.date | None]] = []
    days.value_changed.connect(changes.append)
    main_view.open_start.clicked.connect(lambda: setattr(days, "value", (None, FIRST_DAY)))
    fifteenth = datetime.date(2014, 9, 15)
    main_view.move_end.clicked.connect(lambda: setattr(days, "value", (None, fifteenth)))
    field_id = _widget_id(days.renderer)

    def click_and_read(button: ButtonView) -> list[str | None]:
        response = session.handle_event(_widget_id(button.renderer), "click", {})
        assert response is not None
        field = _swapped(response[0], field_id)  # an open page gets the dates without a reload
        return [
            attributes["value"]
            for tag, attributes in field.descendants
            if tag == "input" and attributes.get("name") == "value"
        ]

    # typed first: the page holds the user's text, which the app's dates replace
    session.handle_event(field_id, "input", {"end": "1", "value": "09/20/2014"})
    typed = [(FIRST_DAY, datetime.date(2014, 9, 20))]

    assert (click_and_read(main_view.open_start), changes) == (["", "09/01/2014"], typed)
    # the end alone of a range already open
    assert (click_and_read(main_view.move_end), changes) == (["", "09/15/2014"], typed)


def test_a_text_area_takes_the_lines_posted_and_finishes_editing_once(
    pipe_main_view: PipeMainView, pipe_client: TestClient
) -> None:
    comment = pipe_main_view.pages.inputs.pipe_form.comment
    field_id = _field_id(comment)
    edited: list[str] = []
    finished: list[None] = []
    comment.text_edited.connect(edited.append)
    comment.editing_finished.connect(lambda: finished.append(None))

    # a form's encoding ends the lines with CRLF; `change` posts the text again
    for event in ("input", "change"):
        pipe_client.post(
            f"/_composeui/widget/{field_id}", data={"value": "North\r\nside", "event": event}
        )

    assert comment.text == "North\nside"
    assert edited == ["North\nside"]
    assert finished == [None]


def test_a_text_area_set_on_the_server_keeps_its_first_new_line(
    pipe_main_view: PipeMainView,
) -> None:
    comment = pipe_main_view.pages.inputs.pipe_form.comment
    field = _part(comment, "field")

    with collect_dirty() as dirty:
        comment.text = "\nindented <b>"

    area = _swapped(render_dirty(dirty), field.widget_id)
    assert area.tag == "textarea"
    # a browser drops a new line just after `<textarea>`: it must not be the text's
    assert area.text == "\n\nindented <b>"


def _inner_of_class(markup: str, name: str) -> str:
    """Get the markup inside the one element of the class `name`, of a tag it doesn't hold."""
    (found,) = re.finditer(rf'<(\w+) class="{name}"[^>]*>(.*?)</\1>', markup, re.DOTALL)
    return found[2]


def test_a_text_editor_set_on_the_server_comes_swapped_with_its_lines_and_file_name() -> None:
    view = DeckMainView()
    view.render(RendererType.WEB)
    deck_id = _widget_id(view.deck.renderer)

    with collect_dirty() as dirty:
        view.deck.text = "\nP ncpus 4"
    html = render_dirty(dirty)
    area = _element(html, f"{deck_id}-text")
    # a browser drops a new line just after `<textarea>`: it must not be the text's
    assert (area.tag, area.text) == ("textarea", "\n\nP ncpus 4")
    assert _element(html, f"{deck_id}-name").text == "study.export"  # its file's name, in its bar
    # a number for each of its lines; the caret at the start, as the field comes
    assert _inner_of_class(html, "cui-editor-lines") == "<span>1</span><span>2</span>"
    assert _inner_of_class(html, "cui-editor-position") == "Line 1, column 1"

    with collect_dirty() as dirty:
        view.deck.export_filename = "run.export"
    html = render_dirty(dirty)
    _swapped(html, deck_id)
    # the page's script saves the area's text under that name
    descendants = _element(html, deck_id).descendants
    (save,) = [attributes for _, attributes in descendants if "data-save-text" in attributes]
    assert (save["data-save-text"], save["data-filename"]) == (f"{deck_id}-text", "run.export")


@pytest.mark.parametrize(
    ("language", "posted"),
    [
        ("python", 'x = "a"\r\ny'),
        (None, 'x = "a"\r\ny'),
        ("python", "1" * (MAX_HIGHLIGHT_SIZE + 1)),  # too long to color after each edit
    ],
    # pytest puts a test's id in an environment variable, which Windows caps at 32 767 chars
    ids=["python", "plain", "too-long"],
)
def test_a_text_editor_s_edit_brings_back_only_its_text_colored_as_posted(
    language: str | None, posted: str
) -> None:
    view = DeckMainView()
    view.deck.language = language
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        deck_id = _widget_id(view.deck.renderer)

        html = client.post(
            f"/_composeui/widget/{deck_id}", data={"value": posted, "event": "input"}
        ).text

    # never the field, which the user types in
    assert _find(html, f"{deck_id}-text") is None
    colors = _find(html, f"{deck_id}-colors")
    if language is None or len(posted) > MAX_HIGHLIGHT_SIZE:
        assert colors is None  # the page shows the text plain, as typed
    else:
        assert colors is not None
        assert colors.attributes["hx-swap-oob"] == "true"
        assert colors.text == '\nx = "a"\ny'  # its first new line, which a browser drops
        # a line per block, its colored parts in it
        assert [tag for tag, attributes in colors.descendants if "class" not in attributes] == [
            "span",
            "span",
        ]
        kinds = {attributes.get("class") for _, attributes in colors.descendants} - {None}
        assert kinds == {"cui-hl-operator", "cui-hl-string"}


def test_a_read_only_text_editor_refuses_an_edit_and_colors_a_longer_text() -> None:
    view = DeckMainView()
    longer = "1" * (MAX_HIGHLIGHT_SIZE + 1)  # too long to color after each edit
    view.deck.text, view.deck.language, view.deck.is_read_only = longer, "python", True
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text
        deck_id = _widget_id(view.deck.renderer)
        assert "readonly" in _element(page, f"{deck_id}-text").attributes
        colors = _element(page, f"{deck_id}-colors").descendants
        assert ("span", {"class": "cui-hl-number"}) in colors  # colored once, as it comes

        # as a stale page's, or a crafted one: the server holds what the page shows
        response = client.post(
            f"/_composeui/widget/{deck_id}", data={"value": "P ncpus 8", "event": "input"}
        )
    assert (response.status_code, view.deck.text) == (400, longer)


class _RecordingLexer:
    """An app's own lexer that records each text it splits, and colors none."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    def get_tokens_unprocessed(self, text: str) -> Iterator[tuple[int, Any, str]]:
        self.texts.append(text)
        return iter(())


def test_a_text_editor_colors_its_text_once_whatever_the_pages_that_show_it() -> None:
    lexer = _RecordingLexer()
    view = DeckMainView()
    view.deck.language, view.deck.is_read_only = lexer, True
    app = WebApplication(build_main_view=lambda: view)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        client.get("/")  # loaded again, as in another tab: a large text would take seconds
        assert lexer.texts == [EXPORT]
        view.deck.text = "P ncpus 4"
        client.get("/")
    assert lexer.texts == [EXPORT, "P ncpus 4"]


@pytest.mark.parametrize("is_read_only", [True, False])
def test_a_text_editor_s_colors_outlive_its_widget_for_the_same_text_alone(
    *, is_read_only: bool
) -> None:
    lexer = _RecordingLexer()
    main_view = LeftPagesMainView()
    script = main_view.router.pipe.script
    script.text, script.language, script.is_read_only = EXPORT, lexer, is_read_only
    session = WebSession(main_view, kept_pages=2)
    before = _element(_show_pages(session, "pipe"), f"{_widget_id(script.renderer)}-colors").text

    _show_pages(session, "pump", "help")
    assert script.renderer is None
    html = _show_pages(session, "pipe")

    assert lexer.texts == [EXPORT]
    assert _element(html, f"{_widget_id(script.renderer)}-colors").text == before
    _show_pages(session, "pump", "help")
    script.text = "P ncpus 4"
    html = _show_pages(session, "pipe")
    assert _element(html, f"{_widget_id(script.renderer)}-colors").text.strip() == "P ncpus 4"
    session.close()


def test_number_and_date_fields_take_a_cleared_value_and_report_a_date_once() -> None:
    view = BookingMainView()
    view.render(RendererType.WEB)
    arrival = view.form.arrival
    changes: list[datetime.date | None] = []
    arrival.value_changed.connect(changes.append)
    field = _part(arrival, "field")

    handle_event(field, "change", {"value": "10/18/2026"})  # the date it has
    handle_event(field, "pick", {"picked": "2026-10-18"})  # picked again in the calendar
    handle_event(field, "change", {"value": ""})  # cleared
    hours = HoursMainView()
    hours.render(RendererType.WEB)
    handle_event(_part(hours.form.opening, "field"), "change", {"value": ""})

    assert changes == [None]
    assert hours.form.opening.value is None


def test_a_text_editor_s_body_takes_its_height() -> None:
    view = SizedDeckMainView()
    view.render(RendererType.WEB)
    renderer = view.deck.renderer
    assert isinstance(renderer, WebRenderer)

    assert f'style="height: {DECK_HEIGHT}px"' in _editor_body(renderer.to_html())

    view.deck.height = None

    assert "style" not in _editor_body(renderer.to_html())


def _editor_body(markup: str) -> str:
    """Get the opening tag of a text editor's body, which holds its lines and its text."""
    match = re.search(r'<div class="cui-editor-body"[^>]*>', markup)
    assert match is not None
    return match.group()


@define_view
class _FinsForm(FormView):
    fins: FormIntInputView = child(FormIntInputView, minimum=5, value=7)


@define_view
class _FinsMainView(MainView):
    form: _FinsForm = child(_FinsForm)


def test_loading_the_page_as_the_user_types_runs_none_of_the_app_s_code() -> None:
    main_view = _FinsMainView()
    session = WebSession(main_view)
    fins = main_view.form.fins
    checked = _count(fins.checked)
    session.page_html()
    session.handle_event(_field_id(fins), "input", {"value": "3"})

    session.page_html()  # another site's link can load it

    assert (fins.value, fins.log_message, checked) == (3, "", [])
    main_view.form.check()
    assert fins.log_message == "At least 5"


def test_a_page_loaded_while_a_field_refuses_its_text_shows_it_with_its_message() -> None:
    main_view = _FinsMainView()
    session = WebSession(main_view)
    fins = main_view.form.fins
    session.page_html()
    session.handle_event(_field_id(fins), "change", {"value": "3"})
    session.handle_event(_field_id(fins), "input", {"value": "-"})  # typed over it, not left

    page = session.page_html()

    assert _element(page, _field_id(fins)).attributes["value"] == "-"
    assert _element(page, _widget_id(_part(fins, "log"))).text == "Not a whole number"


def test_the_page_never_gets_a_password_and_says_that_the_app_has_one() -> None:
    main_view = ServerMainView()
    token = main_view.form.token
    token.placeholder = "hf_..."
    with _Browser(
        WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    ) as browser:
        page = browser.get("/").text
        field_id = f"{_field_id(token)}-field"
        field = _element(page, field_id).attributes
        assert field["placeholder"] == "hf_..."
        # nothing the browser would send to a spelling service, nor a password it saved for another
        assert (field["spellcheck"], field["autocomplete"]) == ("false", "new-password")
        assert f'for="{field_id}"' in page
        route = f"/_composeui/widget/{_field_id(token)}"
        answers = [
            browser.post(route, data={"event": event, "value": "hf_secret"})
            for event in ("input", "change")
        ]
        assert token.text == "hf_secret"
        answers.append(browser.get("/"))
        # the row, drawn again in an answer
        study = main_view.form.study
        study.text_edited.connect(lambda text: setattr(token, "log_message", f"Refused: {text}"))
        study_route = f"/_composeui/widget/{_field_id(study)}"
        answers.append(browser.post(study_route, data={"event": "input", "value": "beam"}))
        assert "Refused: beam" in answers[-1].text
        for path in (route, "/_composeui/jobs", "/_composeui/state"):
            answers.append(browser.get(path))
            assert answers[-1].is_success
        main_view.set_language("fr")
        token.text = "hf_secret_2"
        answers.append(browser.get("/"))

        sent = [f"{answer.url} {answer.headers} {answer.content!r}" for answer in answers]
        assert [answer for answer in sent if "hf_secret" in answer] == []
        placeholders = [
            _element(answer.text, field_id).attributes["placeholder"]
            for answer in (answers[2], answers[-1])
        ]
        assert placeholders == ["Already entered", "Déjà saisi"]


def test_a_password_field_is_marked_invalid_and_is_disabled_with_its_button() -> None:
    main_view = ServerMainView()
    token = main_view.form.token
    session = WebSession(main_view)
    token.log_message = "Refused"
    token.is_enabled = False
    page = session.page_html()
    field = _element(page, f"{_field_id(token)}-field").attributes
    assert (field["aria-invalid"], "disabled" in field) == ("true", True)
    frame = page[page.index(f'id="{_field_id(token)}"') :]
    assert " disabled>" in frame[frame.index("<button") : frame.index("</button>")]


def test_a_session_saved_on_disk_leaves_a_password_out(tmp_path: Path) -> None:
    main_view = ServerMainView()
    main_view.form.study.text = "beam"
    main_view.form.token.text = "hf_secret"
    WebSession(main_view).save_to(tmp_path)
    saved = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert (b"beam" in saved, b"hf_secret" in saved) == (True, False)


def test_a_password_field_left_without_typing_keeps_the_app_s_text() -> None:
    main_view = ServerMainView()
    session = WebSession(main_view)
    token = main_view.form.token
    token.text = "hf_secret"
    session.page_html()

    session.handle_event(_field_id(token), "change", {})  # the page posts no text it doesn't have
    assert token.text == "hf_secret"
    session.handle_event(_field_id(token), "change", {"value": ""})  # emptied by the user
    assert token.text == ""


def test_only_another_password_set_by_the_app_replaces_the_one_typed_in_the_page() -> None:
    main_view = ServerMainView()
    session = WebSession(main_view)
    token = main_view.form.token

    def version() -> str | None:
        return _element(session.page_html(), f"{_field_id(token)}-field").attributes[
            "data-text-version"
        ]

    before = version()
    token.text_edited.connect(lambda text: setattr(token, "text", text.strip()))
    session.handle_event(_field_id(token), "input", {"value": "hf_1"})
    assert version() == before  # set again as it was: the field keeps what the user typed
    session.handle_event(_field_id(token), "input", {"value": "hf_1 "})
    assert version() != before


@define_view
class _ShortView(InputView):
    text: str = attrs.field(default="Pipe", validator=attrs.validators.max_len(4))


@define_view
class _JuneView(DateInputView):
    value: Optional[datetime.date] = attrs.field(
        default=datetime.date(2026, 6, 1), validator=attrs.validators.ge(datetime.date(2026, 6, 1))
    )


@define_view
class _ShortMainView(MainView):
    name: _ShortView = child(_ShortView)
    day: _JuneView = child(_JuneView)


@pytest.mark.parametrize(
    ("name", "typed", "kept"), [("name", "Pipes", "Pipe"), ("day", "2026-05-31", "2026-06-01")]
)
def test_the_answer_to_a_refused_text_brings_the_view_s_once_the_field_is_left(
    name: str, typed: str, kept: str
) -> None:
    main_view = _ShortMainView()
    field = getattr(main_view, name)
    app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
    with _Browser(app) as client:
        client.get("/")
        assert isinstance(field.renderer, WebRenderer)
        field_id = field.renderer.widget_id
        url = f"/_composeui/widget/{field_id}"
        typing = client.post(url, data={"event": "input", "value": typed})
        assert (typing.status_code, field_id in typing.text) == (200, False)
        left = client.post(url, data={"event": "change", "value": typed})
        assert f'value="{kept}"' in left.text
        assert f'value="{typed}"' not in left.text
