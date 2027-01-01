"""Tests of the web containers: pages, rows, grids, splitters, expanders, tabs and lists."""

from __future__ import annotations

import copy
import gc
import itertools
import logging
import re
import sys
import weakref
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any, Optional

import attrs
import pytest
from attrs import Factory
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core._views.base import view_fields
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.core.view import (
    FILL,
    ButtonVariant,
    ButtonView,
    DialogView,
    FormInputView,
    Frame,
    InputView,
    LabelView,
    ListView,
    MainView,
    PageView,
    Router,
    SourceTableView,
    SplitterView,
    TableView,
    TabPage,
    TabView,
    Tone,
    VerticalView,
    View,
    child,
    define_view,
)
from composeui.webcore import order
from composeui.webcore._renderers.containers import _BuiltWhenShown
from composeui.webcore._renderers.navigation import WebMainRenderer
from composeui.webcore.changes import collect_dirty
from composeui.webcore.markup import Html
from composeui.webcore.order import PAGE_HEADER, POST_HEADER
from composeui.webcore.page import SESSION_TAG_HEADER
from composeui.webcore.renderers import RENDERERS
from composeui.webcore.rendertarget import FieldIds, call_in_session
from composeui.webcore.session import FreedWidgetError, WebSession
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    _own_renderers,
    handle_event,
    render_dirty,
)
from tests.containeddialogs import CachedMachinesMainView, Machine
from tests.expander import RecordMainView
from tests.filling import LogMainView, PanesMainView
from tests.frames import FramedMainView, ToneColumn, TonedFramesMainView
from tests.latepages import DialogTabs, LatePagesMainView, StartPage, SummaryTab
from tests.leftpages import FirstInnerPage, LeftPagesMainView, SecondInnerPage
from tests.listview import (
    PIPES,
    RUN_PIPES,
    CachedPipesMainView,
    Pipe,
    PipeExpander,
    PipesMainView,
    ReplacedPipesMainView,
)
from tests.partial import PartialMainView, UnregisteredView
from tests.splitter import SplitterMainView, VerticalSplitterMainView
from tests.tables import (
    Room,
)
from tests.tabs import TabsMainView
from tests.vertical import VerticalMainView

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from markupsafe import Markup
    from starlette.testclient import TestClient

    from tests.pages import PagesMainView


from tests.webcore.support import (
    _Browser,
    _contains,
    _element,
    _field_id,
    _find,
    _page_tag,
    _part,
    _show_pages,
    _swapped,
    _widget_id,
)


@pytest.mark.parametrize(
    ("tone", "colors"),
    [
        (Tone.NEUTRAL, {"border-base-300", "bg-base-200"}),
        (Tone.INFO, {"border-info", "bg-info/10"}),
        (Tone.SUCCESS, {"border-success", "bg-success/10"}),
        (Tone.WARNING, {"border-warning", "bg-warning/10"}),
        (Tone.ERROR, {"border-error", "bg-error/10"}),
    ],
)
def test_a_frame_of_a_tone_takes_its_colors_and_a_frame_inside_keeps_its_own(
    tone: Tone, colors: set[str]
) -> None:
    view = TonedFramesMainView(toned=ToneColumn(frame=Frame(title="State", tone=tone)))
    app = WebApplication(build_main_view=lambda: view).create_starlette_app()
    with _Browser(app) as client:
        page = client.get("/").text

    def fieldset(renderer: object) -> tuple[set[str], str | None]:
        """Get the frame's classes, and the tone that an app's stylesheet selects it by."""
        element = _element(page, _widget_id(renderer))
        assert element.tag == "fieldset"
        classes = set(str(element.attributes.get("class")).split())
        return classes, element.attributes.get("data-cui-tone")

    toned, toned_hook = fieldset(view.toned.renderer)
    assert colors <= toned
    assert "border-base-300" not in toned or tone is Tone.NEUTRAL
    assert toned_hook == tone.name.lower()
    inside, inside_hook = fieldset(view.toned.details.renderer)
    assert "border-base-300" in inside
    assert not any(name.startswith("bg-") for name in inside)
    assert inside_hook is None


def test_only_a_card_frame_has_the_name_that_an_app_s_stylesheet_selects_it_by() -> None:
    view = TonedFramesMainView(toned=ToneColumn(frame=Frame(title="State", card=True)))
    app = WebApplication(build_main_view=lambda: view).create_starlette_app()
    with _Browser(app) as client:
        page = client.get("/").text
    assert "data-cui-card" in _element(page, _widget_id(view.toned.renderer)).attributes
    inside = _element(page, _widget_id(view.toned.details.renderer))
    assert "data-cui-card" not in inside.attributes


def test_a_layout_frame_shows_its_title_as_text_and_is_swapped_when_translated() -> None:
    view = FramedMainView()
    view.column.button.clicked.connect(lambda: view.set_language("fr"))
    app = WebApplication(build_main_view=lambda: view).create_starlette_app()
    with _Browser(app) as client:
        page = client.get("/").text
        row_id = _widget_id(view.row.renderer)
        row = _element(page, row_id)
        assert row.tag == "fieldset"
        assert "data-cui-frame" in row.attributes
        assert any(tag == "legend" for tag, _ in row.descendants)
        assert "Shape" in row.text
        assert _holds(page, row_id, _widget_id(view.row.narrow.renderer))

        grid = _element(page, _widget_id(view.grid.renderer))
        assert grid.tag == "fieldset"
        assert all(tag != "legend" for tag, _ in grid.descendants)

        column = _element(page, _widget_id(view.column.renderer))
        assert "<layout-title> & controls" in column.text
        assert all(tag != "layout-title" for tag, _ in column.descendants)

        button_id = _widget_id(view.column.button.renderer)
        response = client.post(f"/_composeui/widget/{button_id}", data={"event": "click"})
        assert response.status_code == 200
        translated = _swapped(response.text, row_id)
        assert translated.tag == "fieldset"
        assert "Forme" in translated.text


def test_a_tab_view_is_a_tab_list_posting_the_tab_picked_never_swapped_back() -> None:
    view = TabsMainView()
    view.render(RendererType.WEB)
    tabs = view.tabs
    renderer = tabs.renderer
    assert isinstance(renderer, WebRenderer)
    picks: list[int] = []
    tabs.current_changed.connect(picks.append)
    root = _element(renderer.to_html(), renderer.widget_id)
    buttons = [
        attributes for tag, attributes in root.descendants if attributes.get("role") == "tab"
    ]
    panels = [a for _, a in root.descendants if a.get("role") == "tabpanel"]
    assert [b["aria-selected"] for b in buttons] == ["true", "false", "false"]
    assert [b["tabindex"] for b in buttons] == ["0", "-1", "-1"]
    assert ["hidden" in panel for panel in panels] == [False, True, True]
    assert [b["aria-controls"] for b in buttons] == [p["id"] for p in panels]
    # only the current tab's views are sent, and built
    assert "Length: 12 m" in root.text
    assert "Created on Monday" not in root.text
    assert tabs.history.created.renderer is None

    fragments = handle_event(renderer, "select", {"index": "1"})
    assert (tabs.current_index, picks) == (1, [1])
    assert renderer.widget_id not in fragments  # the browser shows it already
    # the answer fills the tab picked and empties the tab left
    assert _swapped(fragments, _widget_id(tabs.history.renderer)).text == "Created on Monday"
    assert _swapped(fragments, _widget_id(tabs.details.renderer)).descendants == []
    for index in ("1", "7", "x"):  # the tab shown, or none: nothing changes
        handle_event(renderer, "select", {"index": index})
    assert (tabs.current_index, picks) == (1, [1])

    def rename() -> None:
        tabs.history.title = "<Changes>"
        tabs.notes.is_visible = False
        tabs.details.length.text = "Length: 15 m"  # on a tab not shown: not sent

    tabs.details.edit.clicked.connect(rename)
    edit = tabs.details.edit.renderer
    assert isinstance(edit, WebRenderer)
    fragments = handle_event(edit, "click", {})
    assert "Length: 15 m" not in fragments
    swapped = _swapped(fragments, renderer.widget_id)
    buttons = [a for _, a in swapped.descendants if a.get("role") == "tab"]
    assert "<Changes>" in swapped.text  # escaped, shown as text
    assert ["hidden" in b for b in buttons] == [False, False, True]

    tabs.notes.is_visible = True
    with collect_dirty() as dirty:  # the code shows a tab not built yet
        tabs.current_index = 2
        fragments = render_dirty(dirty)
    assert "Insulated in 2024" in _swapped(fragments, renderer.widget_id).text


def test_a_tab_shows_its_badge_in_its_name_after_its_title() -> None:
    view = TabsMainView()
    tabs = view.tabs
    tabs.history.badge = "3"
    view.render(RendererType.WEB)
    renderer = tabs.renderer
    assert isinstance(renderer, WebRenderer)

    def tab(markup: str, index: int) -> tuple[str, list[str]]:
        button = _element(markup, f"{renderer.widget_id}-tab-{index}")
        classes = [(a.get("class") or "").split() for _, a in button.descendants]
        return button.text, [" ".join(c) for c in classes if "badge" in c]

    # its text is the tab's name: a screen reader reads the title, then the count
    name, badges = tab(renderer.to_html(), 1)
    assert name == "History 3"
    assert len(badges) == 1
    assert tab(renderer.to_html(), 0) == ("Details", [])

    # set in code, a count that changes as a job runs: only the tabs' labels are sent, not the
    # tab shown, nor whether a tab is picked, which the browser shows before its post arrives
    with collect_dirty() as dirty:
        tabs.notes.badge = "1"  # a tab not built yet
        tabs.history.badge = ""
        tabs.history.title = "Changes"
        fragments = render_dirty(dirty)
    labels = [
        (a["id"], a.get("hx-swap-oob"))
        for _, a in _element(f"<div id='answer'>{fragments}</div>", "answer").descendants
        if "id" in a
    ]
    tab_id = f"{renderer.widget_id}-tab"
    assert labels == [(f"{tab_id}-1-label", "true"), (f"{tab_id}-2-label", "true")]
    assert _element(fragments, f"{tab_id}-1-label").text == "Changes"
    assert _element(fragments, f"{tab_id}-2-label").text == "Notes 1"


def test_a_splitter_shares_its_width_as_its_sizes_and_takes_the_widths_posted() -> None:
    view = SplitterMainView()
    view.render(RendererType.WEB)
    splitter = view.splitter
    renderer = splitter.renderer
    assert isinstance(renderer, WebRenderer)
    root = _element(renderer.to_html(), renderer.widget_id)
    panes = [a for _, a in root.descendants if "data-pane" in a]
    borders = [a for _, a in root.descendants if a.get("role") == "separator"]
    assert [pane["style"] for pane in panes] == [f"--share: {size} 1 0%" for size in (1, 1, 2)]
    # a border between two panes, controlling the one after it, its value where it is
    assert [b["aria-controls"] for b in borders] == [p["id"] for p in panes[1:]]
    assert [b["aria-valuenow"] for b in borders] == ["25", "50"]
    assert {b["aria-orientation"] for b in borders} == {"vertical"}
    assert {b["tabindex"] for b in borders} == {"0"}

    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)
    fragments = handle_event(renderer, "resize", {"lengths": "300,100,400"})
    assert (splitter.sizes, resizes) == ([38, 12, 50], [[38, 12, 50]])
    assert renderer.widget_id not in fragments  # the browser shows it already
    # the sizes it has (a click), or none: nothing changes, nothing reported
    for widths in (
        "300,100,400",
        "300,100",
        "1,x,3",
        "1,-1,3",
        "1,nan,3",
        *(f"{n},{n},{n}" for n in ("1e308", "1e307")),
    ):
        handle_event(renderer, "resize", {"lengths": widths})
    assert (splitter.sizes, len(resizes)) == ([38, 12, 50], 1)

    with collect_dirty() as dirty:  # set in code: sent
        splitter.sizes = [50, 12, 38]
        root = _swapped(render_dirty(dirty), renderer.widget_id)
    panes = [a for _, a in root.descendants if "data-pane" in a]
    assert [pane["style"] for pane in panes] == [f"--share: {size} 1 0%" for size in (50, 12, 38)]

    splitter.settings.is_visible = False  # its share kept, out of the others'
    handle_event(renderer, "resize", {"lengths": "300,0,100"})
    assert splitter.sizes == [75, 12, 25]
    splitter.is_enabled = False
    root = _element(renderer.to_html(), renderer.widget_id)
    borders = [a for _, a in root.descendants if a.get("role") == "separator"]
    assert [b["aria-valuenow"] for b in borders] == ["75", "75"]
    assert {(b["aria-disabled"], b["tabindex"]) for b in borders} == {("true", "-1")}


@define_view
class _QuarterSplitter(SplitterView):
    """Its app rounds the sizes to quarters of the width."""

    sizes: list[int] = attrs.field(
        factory=lambda: [1, 1],
        converter=lambda sizes: [round(4 * size / sum(sizes)) for size in sizes],
    )
    left: LabelView = child(LabelView, text="Left")
    right: LabelView = child(LabelView, text="Right")


@pytest.mark.parametrize(
    ("before", "post", "sizes"),
    [
        pytest.param(
            [2, 2],
            {"lengths": "266,734", "furthest": "952,48"},
            [3, 1],
            id="pressed-again-before-the-page-shows-the-first-press",
        ),
        pytest.param(
            [2, 2],
            {"lengths": "516,484", "furthest": "630,370"},
            [3, 1],
            id="next-sizes-at-the-minimum",
        ),
        pytest.param(
            [3, 1],
            {"lengths": "516,484", "furthest": "600,400"},
            [3, 1],
            id="no-sizes-further-before-the-minimum",
        ),
        pytest.param(
            [2, 2],
            {"lengths": "520,480", "furthest": "520,480"},
            [2, 2],
            id="against-the-minimum",
        ),
        pytest.param([2, 2], {"lengths": "750,250", "furthest": "1,x"}, [2, 2], id="crafted"),
        # its shares are then the view's own, which can be any numbers
        pytest.param([2, 2], {"lengths": "520,480", "furthest": "0,0"}, [2, 2], id="no-length"),
    ],
)
def test_a_key_moves_a_rounded_border_on_or_leaves_it(
    before: list[int], post: dict[str, str], sizes: list[int]
) -> None:
    splitter = _QuarterSplitter(sizes=before)
    splitter.render(RendererType.WEB)
    renderer = splitter.renderer
    assert isinstance(renderer, WebRenderer)
    resizes: list[list[int]] = []
    splitter.resized.connect(resizes.append)

    handle_event(renderer, "resize", post)

    assert splitter.sizes == sizes
    assert resizes == ([sizes] if sizes != before else [])


def test_a_splitter_s_borders_follow_the_language() -> None:
    view = SplitterMainView()
    view.render(RendererType.WEB)
    renderer = view.splitter.renderer
    assert isinstance(renderer, WebRenderer)

    with collect_dirty() as dirty:
        view.set_language("fr")
        root = _swapped(render_dirty(dirty), renderer.widget_id)

    borders = [a for _, a in root.descendants if a.get("role") == "separator"]
    assert [b["aria-label"] for b in borders] == ["Redimensionner les volets"] * 2


def test_a_vertical_splitter_stacks_its_panes_with_a_horizontal_border_between() -> None:
    view = VerticalSplitterMainView()
    view.render(RendererType.WEB)
    splitter = view.splitter
    renderer = splitter.renderer
    assert isinstance(renderer, WebRenderer)
    root = _element(renderer.to_html(), renderer.widget_id)
    panes = [a for _, a in root.descendants if "data-pane" in a]
    (border,) = [a for _, a in root.descendants if a.get("role") == "separator"]
    assert [pane["style"] for pane in panes] == ["--share: 2 1 0%", "--share: 1 1 0%"]
    # each scrolls on its own
    assert all("overflow-auto" in (pane["class"] or "") for pane in panes)
    assert (border["aria-orientation"], border["aria-valuenow"]) == ("horizontal", "67")

    handle_event(renderer, "resize", {"lengths": "100,300"})
    assert splitter.sizes == [25, 75]


def test_an_expander_is_a_details_posting_its_toggles_never_swapped_back() -> None:
    view = RecordMainView()
    view.render(RendererType.WEB)
    record = view.record
    expander = record.renderer
    assert isinstance(expander, WebRenderer)
    toggles: list[bool] = []
    record.toggled.connect(toggles.append)
    record.title = "<Pipe A>"
    details = _element(expander.to_html(), expander.widget_id)
    assert details.tag == "details"
    assert "open" not in details.attributes  # collapsed
    assert "<Pipe A>" in details.text  # escaped, shown as text
    # its views inside, rendered even while collapsed, for their own swaps
    assert _widget_id(record.buttons.edit.renderer) in expander.to_html()

    fragments = handle_event(expander, "toggle", {"open": "true"})
    assert (record.is_expanded, toggles) == (True, [True])
    assert expander.widget_id not in fragments  # the browser opened it already
    handle_event(expander, "toggle", {"open": "true"})  # the server's state posted back
    assert toggles == [True]
    assert "open" in _element(expander.to_html(), expander.widget_id).attributes

    with collect_dirty() as dirty:  # set in code: sent
        record.is_expanded = False
        assert "open" not in _swapped(render_dirty(dirty), expander.widget_id).attributes
    with collect_dirty() as dirty:
        record.title = "Pipe B"
        assert "Pipe B" in _swapped(render_dirty(dirty), expander.widget_id).text

    record.is_enabled = False
    descendants = _element(expander.to_html(), expander.widget_id).descendants
    # its own summary, before the nested expander's
    summary = next(attributes for tag, attributes in descendants if tag == "summary")
    assert summary["tabindex"] == "-1"  # its title can't be focused to toggle it


@pytest.fixture
def pipes() -> Iterator[tuple[TestClient, PipesMainView]]:
    """Serve an app listing pipes, an expander each; yield a client and its main view."""
    views: list[PipesMainView] = []

    class PipesApp(WebApplication[PipesMainView]):
        @override
        def setup_session(self, main_view: PipesMainView) -> None:
            main_view.pipes.items = PIPES
            views.append(main_view)

    app = PipesApp(build_main_view=PipesMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


def test_a_list_view_swaps_only_the_items_its_records_changed(
    pipes: tuple[TestClient, PipesMainView],
) -> None:
    client, view = pipes
    list_id = _widget_id(view.pipes.renderer)
    main_line, ret = view.pipes.item_views
    main_line_id = _widget_id(main_line.renderer)
    page = client.get("/").text
    assert _contains(_element(page, list_id), main_line_id)

    # a pipe added first: the list's items kept, and the one added put in ahead of them
    body = client.post(
        f"/_composeui/widget/{_widget_id(view.add.renderer)}", data={"event": "click"}
    ).text
    feed = view.pipes.item_views[0]
    assert f'id="{list_id}" hx-swap-oob="true"' not in body
    assert f'hx-swap-oob="afterbegin:#{list_id}"' in body
    assert main_line_id not in body
    assert isinstance(feed, PipeExpander)
    feed_delete_id = _widget_id(feed.delete.renderer)
    assert feed_delete_id in body

    # the new item's controls reach the session: deleting it deletes its item only
    body = client.post(f"/_composeui/widget/{feed_delete_id}", data={"event": "click"}).text
    assert [pipe.name for pipe in view.pipes.items] == ["Main line", "Return"]
    assert 'hx-swap-oob="delete"' in body
    assert main_line_id not in body
    assert (
        client.post(f"/_composeui/widget/{feed_delete_id}", data={"event": "click"}).status_code
        == 404
    )

    # pipes added last, then one deleted: each fragment names an item the page holds, as the
    # items kept keep their ids
    held = set(re.findall(rf'id="({list_id}-item-\d+)"', client.get("/").text))

    def follow(body: str) -> None:
        deleted = set(re.findall(rf'id="({list_id}-item-\d+)" hx-swap-oob="delete"', body))
        after = set(re.findall(rf'hx-swap-oob="afterend:#({list_id}-item-\d+)"', body))
        assert deleted | after <= held
        held.difference_update(deleted)
        held.update(set(re.findall(rf'id="({list_id}-item-\d+)"', body)) - deleted)

    branches = itertools.count(1)

    def add_last() -> None:
        kept = [pipe for pipe in view.pipes.items if pipe.name != "Feed"]
        # two side by side: the page holds neither, so no fragment can name the first
        view.pipes.items = [*kept, *(Pipe(f"Branch {next(branches)}", 2) for _ in range(2))]

    view.add.clicked.connect(add_last)
    for _ in range(2):
        follow(
            client.post(
                f"/_composeui/widget/{_widget_id(view.add.renderer)}", data={"event": "click"}
            ).text
        )
    branch = view.pipes.item_views[2]
    assert isinstance(branch, PipeExpander)
    follow(
        client.post(
            f"/_composeui/widget/{_widget_id(branch.delete.renderer)}", data={"event": "click"}
        ).text
    )
    assert [pipe.name for pipe in view.pipes.items] == [
        "Main line",
        "Return",
        "Branch 2",
        "Branch 3",
        "Branch 4",
    ]

    # reordered: the whole list swaps
    view.add.clicked.connect(lambda: setattr(view.pipes, "items", PIPES[::-1]))
    body = client.post(
        f"/_composeui/widget/{_widget_id(view.add.renderer)}", data={"event": "click"}
    ).text
    assert _contains(_swapped(body, list_id), _widget_id(ret.renderer))


def test_a_page_not_shown_is_built_once_shown_with_what_changed_before() -> None:
    view = LatePagesMainView()
    session = WebSession(view)
    page = view.router.rooms
    assert page.rooms.renderer is None  # built once shown: a session doesn't pay for it before
    page.rooms.records = [Room("Hall", 18), Room("Kitchen", 20.5), Room("Attic", 9)]
    page.rooms.sort_column = 1  # temperature
    page.rooms.sort_descending = True

    assert session.open_route("rooms")  # as its address does

    text = _element(session.page_html(), _widget_id(page.rooms.renderer)).text
    assert text.index("Kitchen") < text.index("Hall") < text.index("Attic")
    session.close()


def test_clicking_the_button_changes_a_page_not_shown_once_it_shows(
    pages_views: list[PagesMainView], pages_client: TestClient
) -> None:
    pages_client.get("/results")  # built, then left: its label changes outside the page
    page = pages_client.get("/inputs").text
    (main_view,) = pages_views
    inputs = main_view.router.inputs
    button_id = _widget_id(inputs.submit.renderer)
    button = _element(page, button_id)
    assert (button.tag, button.attributes["type"], button.text) == ("button", "button", "Submit")
    assert "btn-primary" in (button.attributes["class"] or "").split()
    inputs.name.text = "<Ada>"

    response = pages_client.post(f"/_composeui/widget/{button_id}", data={"event": "click"})

    assert response.status_code == 200
    assert response.text == ""  # the clicked button isn't swapped back, nor the label not shown
    results_link = _widget_id(main_view.router.results.action.renderer)
    shown = pages_client.post(
        f"/_composeui/widget/{results_link}", data={"event": "triggered"}
    ).text
    _swapped(shown, _widget_id(main_view.router.renderer))
    assert _find(shown, button_id) is None  # the page left goes
    total = _element(shown, _widget_id(main_view.router.results.total.renderer))
    assert total.text == "Submitted: <Ada>"  # escaped in the markup, the text once parsed

    pages_client.get("/inputs")
    with collect_dirty() as dirty:
        inputs.submit.variant = ButtonVariant.DANGER
        swapped = _swapped(render_dirty(dirty), button_id)
    assert "btn-error" in (swapped.attributes["class"] or "").split()
    assert swapped.attributes["data-variant"] == "danger"  # what an app's stylesheet selects

    inputs.submit.is_enabled = False
    refused = pages_client.post(f"/_composeui/widget/{button_id}", data={"event": "click"})
    assert refused.status_code == 400
    main_view.router.results.total.text = ""
    pages_client.post(f"/_composeui/widget/{button_id}", data={"event": "click"})
    assert main_view.router.results.total.text == ""


def test_disabling_a_container_disables_the_views_in_it() -> None:
    views: list[VerticalMainView] = []

    class ColumnApp(WebApplication[VerticalMainView]):
        @override
        def setup_session(self, main_view: VerticalMainView) -> None:
            views.append(main_view)

    app = ColumnApp(build_main_view=VerticalMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        row, column = view.tables, view.tables.column
        column.table.rows = [["North"], ["South"]]

        def disable_the_row(_rows: list[int]) -> None:
            row.is_enabled = False

        column.table.selection_changed.connect(disable_the_row)
        table_id, button_id = _widget_id(column.table.renderer), _widget_id(column.button.renderer)
        body = client.post(
            f"/_composeui/widget/{table_id}", data={"event": "select", "row": "0"}
        ).text

        # the row swaps whole, the views of the column inside it disabled
        swapped = _swapped(body, _widget_id(row.renderer))
        (button,) = [
            attributes for _, attributes in swapped.descendants if attributes.get("id") == button_id
        ]
        assert "disabled" in button
        assert not any(
            "hx-post" in attributes for tag, attributes in swapped.descendants if tag == "tr"
        )
        # a stale page's posts are refused, as a disabled button's or table's own
        clicked: list[bool] = []
        column.button.clicked.connect(lambda: clicked.append(True))
        assert (
            client.post(f"/_composeui/widget/{button_id}", data={"event": "click"}).status_code
            == 400
        )
        selected = client.post(
            f"/_composeui/widget/{table_id}", data={"event": "select", "row": "1"}
        )
        assert selected.status_code == 400
        assert (column.table.selected_rows, clicked) == ([0], [])


def _holds(markup: str, container_id: str, element_id: str) -> bool:
    """Tell whether the element `container_id` of `markup` holds the element `element_id`."""
    descendants = _element(markup, container_id).descendants
    return any(attributes.get("id") == element_id for _tag, attributes in descendants)


def test_a_view_the_web_doesn_t_render_is_left_out_of_its_container() -> None:
    view = PartialMainView()
    view.render(RendererType.WEB)  # outside any session, as a test or a script does
    assert isinstance(view.renderer, WebMainRenderer)
    item = LabelView(text="Item")
    view.items.item_views = [UnregisteredView(), item]

    page = view.renderer.page_html()

    for container in (view.row, view.column, view.grid, view.splitter, view.expander, view.page):
        assert container.skipped.renderer is None
        assert _holds(page, _widget_id(container.renderer), _widget_id(container.shown.renderer))
    assert view.form.skipped.renderer is None  # a row whose field the web doesn't register
    assert _holds(page, _widget_id(view.form.renderer), _field_id(view.form.shown))
    assert _holds(page, _widget_id(view.items.renderer), _widget_id(item.renderer))
    for bar in (view.menu, view.toolbar):
        assert _holds(page, _widget_id(bar.renderer), _widget_id(bar.shown.renderer))
    view.items.item_views = []  # gone outside any session too
    assert _find(view.renderer.page_html(), _widget_id(item.renderer)) is None


class _FillBoxes(HTMLParser):
    """Collect the ids of the elements right inside a box that fills (`data-fill`)."""

    def __init__(self) -> None:
        super().__init__()
        self._is_box: list[bool] = []  # per open element: whether it fills
        self.ids: list[str | None] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if len(self._is_box) > 0 and self._is_box[-1]:
            self.ids.append(attributes.get("id"))
        if tag not in ("img", "input", "br"):  # void elements: no end tag
            self._is_box.append("data-fill" in attributes)

    @override
    def handle_endtag(self, tag: str) -> None:
        self._is_box.pop()


def _filled_ids(markup: str) -> list[str | None]:
    finder = _FillBoxes()
    finder.feed(markup)
    return finder.ids


def test_a_view_that_fills_is_alone_in_its_box_and_a_splitter_s_views_in_their_panes() -> None:
    main_view = LogMainView()
    main_view.render(RendererType.WEB)
    assert isinstance(main_view.renderer, WebMainRenderer)
    assert _filled_ids(main_view.renderer.page_html()) == [_widget_id(main_view.log.renderer)]

    view = PanesMainView()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)
    panes = view.router.panes.panes
    assert _filled_ids(view.renderer.page_html()) == [
        _widget_id(panes.renderer),
        _widget_id(panes.picture.renderer),
        _widget_id(panes.log.renderer),
    ]


def test_a_tab_s_view_fills_only_in_tabs_that_fill() -> None:
    view = PanesMainView()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)

    view.router.navigate("tabs")
    tabs = view.router.tabs.tabs
    assert _filled_ids(view.renderer.page_html()) == [
        _widget_id(tabs.renderer),
        _widget_id(tabs.log.log.renderer),
    ]

    # the same tabs, on a page they don't fill: else the page would grow for their log
    view.router.navigate("other")
    assert _filled_ids(view.renderer.page_html()) == []


def test_a_row_and_a_column_fill_only_when_their_own_field_fills() -> None:
    view = PanesMainView()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)

    view.router.navigate("runs")
    row = view.router.runs.row
    # the row's count isn't marked: it keeps its own height
    assert _filled_ids(view.renderer.page_html()) == [
        _widget_id(row.renderer),
        _widget_id(row.history.renderer),
        _widget_id(row.history.log.renderer),
        _widget_id(row.run.renderer),
        _widget_id(row.run.tabs.renderer),
        _widget_id(row.run.tabs.log.log.renderer),
    ]

    # the same row, on a page it doesn't fill: else the page would grow for its views
    view.router.navigate("rows")
    assert _filled_ids(view.renderer.page_html()) == []


@define_view
class _TableTab(TabPage):
    title: str = "Rows"
    rows: TableView = attrs.field(factory=TableView, metadata={FILL: True})


@define_view
class _TableTabs(TabView):
    rows: _TableTab = attrs.field(factory=_TableTab)


@define_view
class _TableTabsMainView(MainView):
    tabs: _TableTabs = attrs.field(factory=_TableTabs)


def test_a_tab_refuses_a_view_that_can_t_fill_in_tabs_that_don_t_fill_too() -> None:
    view = _TableTabsMainView()
    view.render(RendererType.WEB)
    assert isinstance(view.renderer, WebMainRenderer)

    with pytest.raises(TypeError, match=r"_TableTab\.rows .* its view can't fill"):
        view.renderer.page_html()


def test_a_list_disabled_is_sent_whole() -> None:
    view = PipesMainView()
    view.render(RendererType.WEB)
    pipes = view.pipes.renderer
    assert isinstance(pipes, WebRenderer)

    with collect_dirty() as dirty:
        view.pipes.is_enabled = False

    assert list(dirty) == [pipes.widget_id]  # with its records' views, disabled too


@pytest.fixture
def replaced_pipes() -> Iterator[tuple[TestClient, ReplacedPipesMainView]]:
    """Serve an app whose Refresh replaces its pipes; yield a client and its main view."""
    views: list[ReplacedPipesMainView] = []

    class PipesApp(WebApplication[ReplacedPipesMainView]):
        @override
        def setup_session(self, main_view: ReplacedPipesMainView) -> None:
            views.append(main_view)

    app = PipesApp(build_main_view=ReplacedPipesMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        yield client, view


def _delete_ids(view: ReplacedPipesMainView) -> list[str]:
    """Get the ids of the Delete buttons of the pipes shown."""
    return [
        _widget_id(item.delete.renderer)
        for item in view.pipes.item_views
        if isinstance(item, PipeExpander)
    ]


def test_a_list_s_records_replaced_again_and_again_never_take_an_id_given_before(
    replaced_pipes: tuple[TestClient, ReplacedPipesMainView],
) -> None:
    """A view gone leaves its address to a new view: its id is not that view's."""
    client, view = replaced_pipes
    refresh_id = _widget_id(view.refresh.renderer)
    given: list[str] = []
    for _ in range(50):
        given.extend(_delete_ids(view))
        client.post(f"/_composeui/widget/{refresh_id}", data={"event": "click"})
        # the records' views gone are freed: a new one may take one's address
        gc.collect()
    names = [pipe.name for pipe in view.pipes.items]

    assert len(set(given)) == len(given)
    # a page that still shows one of them: its click reaches no view
    for delete_id in given:
        response = client.post(f"/_composeui/widget/{delete_id}", data={"event": "click"})
        assert response.status_code == 404
    assert [pipe.name for pipe in view.pipes.items] == names


def test_a_stale_tab_s_delete_of_a_record_replaced_since_deletes_nothing(
    replaced_pipes: tuple[TestClient, ReplacedPipesMainView],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two tabs of one session: the stale one's Deletes name views that are gone.

    The stale tab showed each list the other tab replaced. Its posts come late too, each
    admitted as a hole in its page's order (`PostOrder`).
    """
    client, view = replaced_pipes
    # a post's turn waits for the holes before it: not long here
    monkeypatch.setattr(order, "ORDER_TIMEOUT", 0.01)
    page = client.get("/").text
    tag = _page_tag(page)
    assert all(_find(page, delete_id) is not None for delete_id in _delete_ids(view))
    refresh_id = _widget_id(view.refresh.renderer)
    stale_ids: list[str] = []
    for run in range(50):
        stale_ids.extend(_delete_ids(view))
        client.post(
            f"/_composeui/widget/{refresh_id}",
            data={"event": "click"},
            headers={
                SESSION_TAG_HEADER: tag,
                PAGE_HEADER: "b" * 32,
                POST_HEADER: str(run + 1),
            },
        )
        # the records' views gone are freed: a new one may take one's address
        gc.collect()
    names = [pipe.name for pipe in view.pipes.items]

    responses: list[int] = []
    # the stale tab's posts, a few at a time, the last sent first: the others come late
    for start in range(0, len(stale_ids), RUN_PIPES):
        batch = stale_ids[start : start + RUN_PIPES]
        for offset, delete_id in reversed(list(enumerate(batch))):
            response = client.post(
                f"/_composeui/widget/{delete_id}",
                data={"event": "click"},
                headers={
                    SESSION_TAG_HEADER: tag,
                    PAGE_HEADER: "a" * 32,
                    POST_HEADER: str(start + offset + 1),
                },
            )
            responses.append(response.status_code)

    assert set(responses) == {404}
    assert [pipe.name for pipe in view.pipes.items] == names


def _field_views(main_view: MainView) -> list[View]:
    """Get the views in `main_view`'s fields, below it too, it included."""
    views: list[View] = [main_view]
    for current in views:
        for field in view_fields(type(current)):
            value = getattr(current, field.name)
            if isinstance(value, View) and all(value is not seen for seen in views):
                views.append(value)
    return views


def _widget_ids(view: View) -> list[str]:
    """Get the ids of `view`'s widgets: none for a view not rendered on the web."""
    renderer = view.renderer
    renderers: list[object] = (
        list(renderer.renderers) if isinstance(renderer, RendererContainer) else [renderer]
    )
    return [r.widget_id for r in renderers if isinstance(r, WebRenderer)]


def test_a_view_in_a_field_of_a_page_built_late_takes_its_field_s_number() -> None:
    """A page's views are numbered as their page is first built, by a walk of the main view.

    A view that the app put in a field since the session started, inside views not
    rendered yet, takes its field's number too, which no other view holds. A dialog there
    was rendered at the start: one that replaces it takes a number of the counter, so a late
    answer to the old dialog reaches neither.
    """
    view = LatePagesMainView()
    session = WebSession(view)
    page = view.router.dialogs
    old_tool = page.tabs.tools.tool
    old_tool_id = _widget_id(old_tool.renderer)
    page.tabs.summary.name = InputView()  # a tab not built, on a page not built
    page.tabs.tools.tool = DialogView(title="Tool", text="Run the other tool?")

    assert session.open_route("dialogs")
    page.tabs.current_index = 1  # the tools' tab, built now
    assert session.open_route("rooms")

    owners: dict[str, View] = {}
    for field_view in _field_views(view):
        for widget_id in _widget_ids(field_view):
            assert widget_id not in owners
            owners[widget_id] = field_view
    counted = [widget_id for widget_id in owners if widget_id.startswith("cui-0")]
    (tool_id,) = _widget_ids(page.tabs.tools.tool)
    assert counted == [tool_id]
    assert tool_id != old_tool_id
    answers: list[str] = []
    old_tool.accepted.connect(lambda: answers.append("old"))
    page.tabs.tools.tool.accepted.connect(lambda: answers.append("new"))
    old_tool.open()
    assert session.handle_event(old_tool_id, "accept", {}) is None
    assert answers == []
    (name_id,) = _widget_ids(page.tabs.summary.name)
    assert session.renderers[name_id] is page.tabs.summary.name.renderer
    session.close()


@define_view
class _NotedMainView(MainView):
    """A main view whose note each session may add: the app's own has none."""

    note: Optional[LabelView] = None


def test_a_view_that_a_session_puts_in_a_field_left_empty_takes_a_number_of_its_own() -> None:
    """The app numbers its own main view's fields: a session's own view takes the next one."""
    field_ids = FieldIds(_NotedMainView())
    sessions = []
    for _ in range(2):
        main_view = _NotedMainView()
        main_view.note = LabelView(text="Note")
        sessions.append(WebSession(main_view, field_ids=field_ids))

    first, second = (session.main_view for session in sessions)
    assert isinstance(first, _NotedMainView)
    assert isinstance(second, _NotedMainView)
    ids = [widget_id for view in _field_views(first) for widget_id in _widget_ids(view)]
    assert len(set(ids)) == len(ids)
    assert not any(widget_id.startswith("cui-0") for widget_id in ids)
    assert first.note is not None
    assert second.note is not None
    assert _widget_ids(first.note) == _widget_ids(second.note)  # the same in each session
    for session in sessions:
        session.close()


@define_view
class _NotedLatePagesMainView(LatePagesMainView):
    """Late pages with a note that each session may add, ahead of the pages' views."""

    note: Optional[LabelView] = None


def test_a_page_built_late_takes_the_app_s_ids_with_a_field_the_app_left_empty_filled() -> None:
    """The numbers are the fields' paths' of the app, not their places in the walk."""
    field_ids = FieldIds(_NotedLatePagesMainView())
    noted, plain = _NotedLatePagesMainView(), _NotedLatePagesMainView()
    noted.note = LabelView(text="Note")  # a field ahead of the page's views, empty in the app's
    sessions = [WebSession(noted, field_ids=field_ids), WebSession(plain, field_ids=field_ids)]

    for session in sessions:
        assert session.open_route("rooms")

    noted_ids = _widget_ids(noted.router.rooms.rooms)
    assert noted_ids == _widget_ids(plain.router.rooms.rooms)
    assert not any(widget_id.startswith("cui-0") for widget_id in noted_ids)
    for session in sessions:
        session.close()


@define_view
class _TabsThenNotePage(PageView):
    route = "notes"
    page_title = "Notes"

    tabs: DialogTabs = attrs.Factory(DialogTabs)
    note: LabelView = child(LabelView, text="Note")


@define_view
class _NotesRouter(Router):
    start: StartPage = attrs.Factory(StartPage)
    notes: _TabsThenNotePage = attrs.Factory(_TabsThenNotePage)


@define_view
class _NotesMainView(MainView):
    router: _NotesRouter = attrs.Factory(_NotesRouter)


def test_a_field_after_tabs_built_with_their_page_takes_its_field_s_number() -> None:
    """The tabs' build, within their page's, leaves the page's numbers to the views after."""
    view = _NotesMainView()
    session = WebSession(view)

    assert session.open_route("notes")

    (note_id,) = _widget_ids(view.router.notes.note)
    assert not note_id.startswith("cui-0")
    session.close()


def test_a_record_s_view_that_the_app_gives_back_takes_events_again_and_none_while_gone() -> None:
    """An app may keep a record's view, as a cache does, and give it back when shown again.

    While gone, it sends no fragment, which the page has no element for, and takes no event.
    """
    views: list[CachedPipesMainView] = []

    class PipesApp(WebApplication[CachedPipesMainView]):
        @override
        def setup_session(self, main_view: CachedPipesMainView) -> None:
            views.append(main_view)

    app = PipesApp(build_main_view=CachedPipesMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/")
        (view,) = views
        main_line = view.pipes.item_views[0]
        assert isinstance(main_line, PipeExpander)
        delete_id = _widget_id(main_line.delete.renderer)
        length_id = _widget_id(main_line.length.renderer)

        def click(button: ButtonView) -> str:
            response = client.post(
                f"/_composeui/widget/{_widget_id(button.renderer)}", data={"event": "click"}
            )
            assert response.status_code == 200
            return str(response.text)

        click(view.hide)
        view.hide.clicked.connect(lambda: setattr(main_line.length, "text", "Length: 13 m"))
        while_gone = click(view.hide)
        refused = client.post(f"/_composeui/widget/{delete_id}", data={"event": "click"})
        shown = click(view.show)
        deleted = client.post(f"/_composeui/widget/{delete_id}", data={"event": "click"})

    assert _find(while_gone, length_id) is None
    assert refused.status_code == 404
    assert _find(shown, delete_id) is not None  # the same ids, shown again
    assert deleted.status_code == 200
    assert [pipe.name for pipe in view.pipes.items] == ["Return"]


@define_view
class _CachedNames(ListView[str]):
    """A form row per name, whose views it keeps: a name shown again gets its row back."""

    _cache: dict[str, View] = attrs.field(factory=dict, init=False, eq=False, repr=False)

    @override
    def build_item(self, item: str) -> View:
        if item not in self._cache:
            self._cache[item] = FormInputView(label=item)
        return self._cache[item]


@define_view
class _CachedNamesMainView(MainView):
    names: _CachedNames = attrs.Factory(_CachedNames)


def test_a_form_row_that_the_app_gives_back_to_a_list_takes_events_again() -> None:
    """A form row's view has a renderer per part: each comes back."""
    view = _CachedNamesMainView()
    view.names.items = ["Name", "Code"]
    session = WebSession(view)
    row = view.names.item_views[0]
    assert isinstance(row, FormInputView)
    field_id = _part(row, "field").widget_id

    view.names.items = ["Code"]
    refused = session.handle_event(field_id, "input", {"value": "Tee"})
    view.names.items = ["Name", "Code"]
    taken = session.handle_event(field_id, "input", {"value": "Tee"})

    assert refused is None
    assert taken is not None
    assert row.text == "Tee"
    session.close()


@define_view
class _TwoNotesMainView(MainView):
    """Two notes, which a session may fill with one view."""

    first: Optional[LabelView] = None
    second: Optional[LabelView] = None


def test_a_view_in_two_fields_takes_the_number_of_the_first() -> None:
    field_ids = FieldIds(_TwoNotesMainView())
    shared, alone = _TwoNotesMainView(), _TwoNotesMainView()
    shared.first = shared.second = LabelView(text="Note")
    alone.first = LabelView(text="Note")
    sessions = [WebSession(view, field_ids=field_ids) for view in (shared, alone)]

    assert shared.first is not None
    assert alone.first is not None
    assert _widget_ids(shared.first) == _widget_ids(alone.first)
    for session in sessions:
        session.close()


@define_view
class _Step(VerticalView):
    """A step's button, with views that decide on their events themselves."""

    button: ButtonView = attrs.Factory(ButtonView)
    confirm: DialogView = child(DialogView, text="Skip the step?")
    log: SourceTableView = attrs.Factory(SourceTableView)


@define_view
class _Steps(ListView[str]):
    """A step per name."""

    @override
    def build_item(self, item: str) -> View:
        return _Step(button=ButtonView(text=item))


@define_view
class _Machine(VerticalView):
    steps: _Steps = attrs.Factory(_Steps)


@define_view
class _CachedMachines(ListView[str]):
    """A machine per name, whose views it keeps."""

    _cache: dict[str, View] = attrs.field(factory=dict, init=False, eq=False, repr=False)

    @override
    def build_item(self, item: str) -> View:
        return self._cache.setdefault(item, _Machine())


@define_view
class _CachedMachinesMainView(MainView):
    """Machines that Hide and Show hide and show; Add adds a step to the first, shown or not."""

    hide: ButtonView = child(ButtonView, text="Hide")
    show: ButtonView = child(ButtonView, text="Show")
    add: ButtonView = child(ButtonView, text="Add a step")
    machines: _CachedMachines = attrs.Factory(_CachedMachines)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.machines.items = ["Press"]
        machine = self.machines.item_views[0]
        assert isinstance(machine, _Machine)
        self.hide.clicked.connect(lambda: setattr(self.machines, "items", []))
        self.show.clicked.connect(lambda: setattr(self.machines, "items", ["Press"]))
        self.add.clicked.connect(
            lambda: setattr(machine.steps, "items", [*machine.steps.items, "Load"])
        )


def test_a_view_that_a_dropped_record_makes_is_dropped_with_it_until_it_comes_back() -> None:
    """A nested list's new item, of a record that its list dropped, is the record's: gone."""
    view = _CachedMachinesMainView()
    session = WebSession(view)
    machine = view.machines.item_views[0]
    assert isinstance(machine, _Machine)

    def click(button: View) -> str:
        result = session.handle_event(_widget_id(button.renderer), "click", {})
        assert result is not None
        return result[0]

    click(view.hide)
    added = click(view.add)  # from a button the page shows
    (step,) = machine.steps.item_views
    assert isinstance(step, _Step)
    step_id = _widget_id(step.button.renderer)
    # a dialog and a large table, whose `dispatch` decides by event, too
    events = [(step_id, "click"), (_widget_id(step.confirm.renderer), "reject")]
    events.append((_widget_id(step.log.renderer), "scroll"))
    for widget_id, event in events:
        with pytest.raises(UnsupportedEventError):
            session.handle_event(widget_id, event, {"start": "0"})
    view.hide.clicked.connect(lambda: setattr(step.button, "text", "Unload"))
    changed = click(view.hide)  # the new item itself changes
    shown = click(view.show)
    step.confirm.open()
    taken = [session.handle_event(widget_id, event, {"start": "0"}) for widget_id, event in events]

    assert step_id not in added
    assert step_id not in changed
    assert _widget_id(machine.steps.renderer) not in added
    assert step_id in shown
    assert None not in taken
    session.close()


def test_a_change_to_a_record_s_view_dropped_and_given_back_before_a_send_goes_out() -> None:
    """Three changes from a job before one answer: a label set, its record gone, then back."""
    view = CachedMachinesMainView()
    session = WebSession(view)
    (machine,) = view.machines.item_views
    assert isinstance(machine, Machine)
    text_id = _widget_id(machine.text.renderer)
    session.page_html()  # the page that the browser shows: then a list sends its changes alone

    # each as a job's callback runs, apart from any request
    call_in_session(session, lambda: setattr(machine.text, "text", "Lathe"))
    call_in_session(session, lambda: setattr(view.machines, "items", []))
    call_in_session(session, lambda: setattr(view.machines, "items", ["Machine 1"]))
    answer = session.handle_event(_widget_id(view.show.renderer), "click", {})

    assert view.machines.item_views == [machine]
    assert answer is not None
    assert _element(answer[0], text_id).text.strip() == "Lathe"
    session.close()


@define_view
class _NoteBox(VerticalView):
    note: LabelView = child(LabelView, text="Old")


@define_view
class _NoteTab(TabPage):
    box: _NoteBox = attrs.Factory(_NoteBox)


@define_view
class _NoteTabs(TabView):
    summary: SummaryTab = child(SummaryTab, title="Summary")
    notes: _NoteTab = child(_NoteTab, title="Notes")


@define_view
class _BorrowedNotes(ListView[str]):
    """A record per name, the note of a tab when first shown: a view in a field, kept."""

    @override
    def build_item(self, item: str) -> View:
        tab: _NoteTab = self.__dict__["tab"]
        cache: dict[str, View] = self.__dict__.setdefault("cache", {})
        return cache.setdefault(item, tab.box.note)


@define_view
class _BorrowedNoteMainView(MainView):
    """A tab not built yet, whose note a list shows, which Hide and Show hide and show."""

    hide: ButtonView = child(ButtonView, text="Hide")
    show: ButtonView = child(ButtonView, text="Show")
    notes: _BorrowedNotes = attrs.Factory(_BorrowedNotes)
    tabs: _NoteTabs = attrs.Factory(_NoteTabs)

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        self.notes.__dict__["tab"] = self.tabs.notes
        self.notes.items = ["Note"]
        self.hide.clicked.connect(lambda: setattr(self.notes, "items", []))
        self.show.clicked.connect(lambda: setattr(self.notes, "items", ["Note"]))


def test_a_field_s_view_that_a_list_gives_back_keeps_its_id_from_the_view_in_its_field_since() -> (
    None
):
    """A list drops a view of a field, whose field the app fills again: the ids stay apart.

    The field's new view, built with its tab meanwhile, takes a number of the counter.
    """
    view = _BorrowedNoteMainView()
    session = WebSession(view)
    old = view.tabs.notes.box.note
    old_id = _widget_id(old.renderer)
    session.handle_event(_widget_id(view.hide.renderer), "click", {})
    new = LabelView(text="New")
    view.tabs.notes.box.note = new  # in a box not built: no renderer to tell
    view.tabs.current_index = 1  # the tab built now
    session.handle_event(_widget_id(view.show.renderer), "click", {})
    page = session.page_html()

    assert view.notes.item_views == [old]
    assert _widget_id(old.renderer) == old_id
    assert page.count(f'id="{old_id}"') == 1
    assert page.count(f'id="{_widget_id(new.renderer)}"') == 1
    old.text = "Older"
    assert _element(session.page_html(), old_id).text.strip() == "Older"
    session.close()


def _page_views(page: PageView) -> list[View]:
    """Get the views of `page`, but those of a tab or a page not built, and its dialogs.

    Nor the entry that shows a page, which no page holds.
    """
    views: list[View] = []
    left = list(page.content_views)
    while len(left) > 0:
        view = left.pop()
        if isinstance(view, DialogView):
            continue
        views.append(view)
        renderer = view.renderer
        if not isinstance(renderer, _BuiltWhenShown) or renderer.is_built:
            left.extend(view.content_views if isinstance(view, PageView) else view.children_views)
    return views


def _page_ids(page: PageView) -> list[str]:
    return [widget_id for view in _page_views(page) for widget_id in _widget_ids(view)]


def test_a_page_shown_again_has_the_ids_and_the_values_that_its_views_have_since() -> None:
    main_view = LeftPagesMainView()
    page = main_view.router.pipe
    session = WebSession(main_view, kept_pages=2)
    page.look.current_index = 1  # a tab built on its own, after its page
    first_ids = _page_ids(page)
    _show_pages(session, "pump", "help")
    assert page.name.renderer is None

    def change() -> None:
        page.name.text = "Feed"
        page.notes.items[0].text = "Checked"
        page.length.text = "12"

    call_in_session(session, change)  # as a job's callback does
    _show_pages(session, "pipe")
    assert len(_page_ids(page)) < len(first_ids)  # without the tab not shown
    page.look.current_index = 0
    html = session.page_html()

    assert _page_ids(page) == first_ids
    for widget_id, value in (
        (_widget_id(page.name.renderer), "Feed"),
        (_widget_id(page.notes.items[0].renderer), "Checked"),
        (_field_id(page.length), "12"),
    ):
        assert _element(html, widget_id).attributes["value"] == value
    session.close()


def test_the_widgets_of_a_page_freed_go_at_once() -> None:
    """Without the garbage collector, which the tests turn off: a server's runs late."""
    main_view = LeftPagesMainView()
    page = main_view.router.pipe
    kept_note = page.notes.items[0]
    session = WebSession(main_view, kept_pages=2)
    _show_pages(session, "pipe")
    list_renderer = weakref.ref(page.notes.renderer)
    page.notes.items = page.notes.items[1:]  # the app keeps the note dropped
    widgets = {
        renderer.widget_id: weakref.ref(renderer)
        for view in _page_views(page)
        for renderer in _own_renderers(view)
    }

    _show_pages(session, "pump", "help")

    assert len(widgets) > 10
    assert [widget_id for widget_id, widget in widgets.items() if widget() is not None] == []
    assert kept_note.renderer is not None
    assert list_renderer() is None
    session.close()


def test_a_view_freed_takes_its_id_back_from_a_copy_before_it_in_its_page() -> None:
    main_view = LeftPagesMainView()
    notes = main_view.router.pipe.notes
    note = notes.items[0]
    session = WebSession(main_view, kept_pages=2)
    note_id = _widget_id(note.renderer)
    copy_of_note = copy.copy(note)  # with its renderer
    notes.items = [copy_of_note, note]

    _show_pages(session, "help", "about", "pipe")

    assert _widget_id(note.renderer) == note_id
    assert _widget_id(copy_of_note.renderer) != note_id
    session.close()


@pytest.mark.parametrize("copied", ["built", "freed"])
def test_a_copy_of_a_view_freed_never_takes_its_id(copied: str) -> None:
    """Another tab's post to the id would reach the copy, which the user never saw there."""
    main_view = LeftPagesMainView()
    router = main_view.router
    note = router.pipe.notes.items[0]
    session = WebSession(main_view, kept_pages=2)
    note_id = _widget_id(note.renderer)
    if copied == "built":
        copy_of_note = copy.copy(note)  # with its renderer
        _show_pages(session, "help", "about")
    else:
        _show_pages(session, "help", "about")
        copy_of_note = copy.copy(note)  # with its number
    router.pump.notes.items = [copy_of_note]

    _show_pages(session, "pump")
    assert _widget_id(copy_of_note.renderer) != note_id
    with pytest.raises(FreedWidgetError):
        session.handle_event(note_id, "change", {"value": "A"})
    _show_pages(session, "pipe")

    assert _widget_id(note.renderer) == note_id
    session.handle_event(note_id, "change", {"value": "A"})
    assert (note.text, copy_of_note.text) == ("A", "First note")
    session.close()


def test_a_copy_shown_after_the_view_freed_came_back_takes_an_id_of_its_own() -> None:
    main_view = LeftPagesMainView()
    router = main_view.router
    note = router.pipe.notes.items[0]
    session = WebSession(main_view, kept_pages=2)
    note_id = _widget_id(note.renderer)
    copy_of_note = copy.copy(note)  # with its renderer
    router.pump.notes.items = [copy_of_note]
    _show_pages(session, "help", "about", "pipe", "pump")

    assert _widget_id(note.renderer) == note_id
    assert _widget_id(copy_of_note.renderer) != note_id
    session.close()


def test_a_record_dropped_and_given_back_while_its_page_is_freed_keeps_its_id() -> None:
    main_view = LeftPagesMainView()
    notes = main_view.router.pipe.notes
    first, second = notes.items
    session = WebSession(main_view, kept_pages=2)
    ids = [_widget_id(note.renderer) for note in (first, second)]
    notes.items = [second]
    _show_pages(session, "pump", "help")

    notes.items = [first, second]
    _show_pages(session, "pipe")

    assert [_widget_id(note.renderer) for note in (first, second)] == ids
    session.handle_event(ids[0], "change", {"value": "A"})
    assert first.text == "A"
    session.close()


def test_a_record_deleted_once_its_page_is_built_again_is_gone_until_given_back() -> None:
    main_view = LeftPagesMainView()
    notes = main_view.router.pipe.notes
    first, second = notes.items
    session = WebSession(main_view, kept_pages=2)
    first_id = _widget_id(first.renderer)
    _show_pages(session, "pump", "help", "pipe")

    notes.items = [second]
    # no longer a widget freed, whose post reloads the page
    assert session.handle_event(first_id, "change", {"value": "late"}) is None
    notes.items = [first, second]

    assert _widget_id(first.renderer) == first_id
    session.handle_event(first_id, "change", {"value": "A"})
    assert first.text == "A"
    session.close()


def test_a_router_in_a_page_frees_its_own_pages_left() -> None:
    main_view = LeftPagesMainView()
    inner = main_view.router.inner.router
    session = WebSession(main_view, kept_pages=2)
    names = [inner.first.name, inner.second.name, inner.third.name]
    _show_pages(session, "inner")
    first_id, table_id = _widget_id(names[0].renderer), _widget_id(inner.first.pumps.renderer)
    session.handle_event(table_id, "open_editor", {"column": "0"})
    for page in (inner.second, inner.third):
        inner.navigate(page.route)
        session.page_html()
    assert [name.renderer is None for name in names] == [True, False, False]

    _show_pages(session, "help", "about")  # the page around them goes too
    assert [name.renderer is None for name in names] == [True, True, True]
    _show_pages(session, "inner")
    inner.navigate(inner.first.route)
    html = session.page_html()
    assert _element(html, first_id).tag == "input"
    assert _widget_id(names[0].renderer) == first_id
    assert _find(html, f"{table_id}-value") is not None  # the filter being written
    session.close()


@pytest.mark.parametrize("left", ["pipe", "pump"])
def test_a_view_on_two_pages_stays_while_one_of_them_does(left: str) -> None:
    """The page that adopted it last is the one left, or the other one."""
    main_view = LeftPagesMainView()
    router = main_view.router
    shared = router.pipe.slots
    note = shared.first
    assert note is not None
    router.pump.notes.items = [note]
    session = WebSession(main_view, kept_pages=2)
    _show_pages(session, "pipe", "pump")  # the pump's page adopts it last
    freed: PageView = router.pipe
    kept: PageView = router.pump
    if left == "pump":
        freed, kept = kept, freed
        _show_pages(session, "pipe")
    _show_pages(session, "help")
    assert freed.content_views[0].renderer is None

    note_id = _widget_id(note.renderer)
    answer = session.handle_event(note_id, "change", {"value": "A"})
    assert answer is not None
    assert note.text == "A"
    html = _show_pages(session, kept.route)
    assert _element(html, note_id).attributes["value"] == "A"
    kept.is_enabled = False  # the page that it is still on holds it
    with pytest.raises(UnsupportedEventError):
        session.handle_event(note_id, "change", {"value": "B"})

    _show_pages(session, "help", "about")  # the last of the two goes: so does the widget
    assert note.renderer is None
    session.close()


def test_the_dialogs_of_a_page_freed_still_open_and_follow_it() -> None:
    main_view = LeftPagesMainView()
    page = main_view.router.pipe
    confirm = page.slots.confirm
    accepted: list[None] = []
    confirm.accepted.connect(lambda: accepted.append(None))
    session = WebSession(main_view, kept_pages=2)
    column = weakref.ref(page.slots.renderer)
    _show_pages(session, "pump", "help")
    assert column() is None

    confirm.open()
    confirm_id = _widget_id(confirm.renderer)
    assert "Sure?" in _element(_show_pages(session, "help"), confirm_id).text
    page.slots.is_enabled = False  # its container, which has no widget
    session.handle_event(confirm_id, "accept", {})
    assert accepted == []  # ignored, as a disabled dialog's own
    page.slots.is_enabled = True
    session.handle_event(confirm_id, "accept", {})
    assert accepted == [None]

    _show_pages(session, "pipe")
    confirm.open()
    page.slots.is_enabled = False  # its container is its parent again
    assert "disabled" in _find_tag(session.page_html(), confirm_id, "button")
    session.close()


def test_a_dialog_on_two_pages_follows_the_one_whose_widgets_stay() -> None:
    main_view = LeftPagesMainView()
    router = main_view.router
    confirm = router.pump.slots.confirm = router.pipe.slots.confirm
    accepted: list[None] = []
    confirm.accepted.connect(lambda: accepted.append(None))
    session = WebSession(main_view, kept_pages=2)
    _show_pages(session, "pump", "help")
    assert router.pipe.slots.renderer is None

    confirm.open()
    router.pump.slots.is_enabled = False
    session.handle_event(_widget_id(confirm.renderer), "accept", {})
    assert accepted == []  # disabled with the page that still has its widgets
    session.close()


def test_a_dialog_replaced_while_its_page_is_freed_goes_for_the_new_one() -> None:
    main_view = LeftPagesMainView()
    slots = main_view.router.pipe.slots
    session = WebSession(main_view, kept_pages=2)
    old_id = _widget_id(slots.confirm.renderer)
    _show_pages(session, "pump", "help")
    slots.confirm = DialogView(title="Delete", text="Delete all?")

    html = _show_pages(session, "pipe")
    assert _find(html, old_id) is None
    assert session.handle_event(old_id, "accept", {}) is None
    slots.confirm.open()
    dialog = _element(session.page_html(), _widget_id(slots.confirm.renderer))
    assert "Delete all?" in dialog.text
    session.close()


def _find_tag(markup: str, element_id: str, tag: str) -> dict[str, str | None]:
    """Get the attributes of the first `tag` in an element."""
    return next(a for name, a in _element(markup, element_id).descendants if name == tag)


def test_a_page_freed_that_fails_to_build_again_keeps_its_ids_for_the_next_time() -> None:
    other_view = LeftPagesMainView()
    other_session = WebSession(other_view)
    main_view = LeftPagesMainView()
    page = main_view.router.pipe
    session = WebSession(main_view, kept_pages=2)
    first_ids = _page_ids(page)
    _show_pages(session, "pump", "help")

    own, page.slots.first = page.slots.first, other_view.router.pipe.name
    with pytest.raises(ValueError, match="another web session"):
        session.open_route("pipe")
    assert page.length.renderer is None
    assert all(session.is_freed(widget_id) for widget_id in first_ids)

    page.slots.first = own
    _show_pages(session, "help", "pipe")
    assert _page_ids(page) == first_ids
    session.close()
    other_session.close()


@define_view
class _CounterView(View):
    """A made-up view, whose renderer counts what the user did since it was built."""

    _renderer_key = "tests_counter"


class _CounterRenderer(WebRenderer[_CounterView]):
    _role = "counter"

    def __init__(self, view: _CounterView) -> None:
        super().__init__(view)
        self.clicks: list[str] = []

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        self.clicks.append(event)

    @override
    def kept_state(self) -> object | None:
        return self.clicks if len(self.clicks) > 0 else None

    @override
    def restore_state(self, state: Any) -> None:
        self.clicks = state

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html("<p {}>{}</p>").format(self._root_attributes(oob=oob), len(self.clicks))


@define_view
class _CountedTab(TabPage):
    counter: Optional[_CounterView] = Factory(_CounterView)


@define_view
class _PlainTab(TabPage):
    name: InputView = Factory(InputView)


@define_view
class _CountedTabs(TabView):
    plain: _PlainTab = child(_PlainTab, title="Plain")
    counted: _CountedTab = child(_CountedTab, title="Counted")


@define_view
class _CountedPage(PageView):
    route = "counted"
    page_title = "Counted"

    counter: _CounterView = Factory(_CounterView)
    tabs: _CountedTabs = Factory(_CountedTabs)


@define_view
class _CountedRouter(Router):
    counted: _CountedPage = Factory(_CountedPage)
    first: FirstInnerPage = Factory(FirstInnerPage)
    second: SecondInnerPage = Factory(SecondInnerPage)


@define_view
class _CountedMainView(MainView):
    app_title = "Counted"
    extension = ".counted"

    router: _CountedRouter = Factory(_CountedRouter)


def _counted_id(page: _CountedPage) -> str:
    """Get the id of the counter in the tab of `page`."""
    counter = page.tabs.counted.counter
    assert counter is not None
    return _widget_id(counter.renderer)


@pytest.fixture
def counted(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[WebSession, _CountedPage]]:
    """Get a page of two counters, one in a tab not shown first, each clicked twice.

    Its parameter is the `_role` of their renderers, if a test gives one.
    """
    monkeypatch.setattr(_CounterRenderer, "_role", getattr(request, "param", "counter"))
    monkeypatch.setitem(RENDERERS, "tests_counter", _CounterRenderer)
    main_view = _CountedMainView()
    page = main_view.router.counted
    session = WebSession(main_view, kept_pages=2)
    page.tabs.current_index = 1
    for _ in range(2):
        session.handle_event(_widget_id(page.counter.renderer), "click", {})
        session.handle_event(_counted_id(page), "click", {})
    page.tabs.current_index = 0
    yield session, page
    session.close()


def _shown_count(session: WebSession, counter: _CounterView | None) -> str:
    assert counter is not None
    return _element(session.page_html(), _widget_id(counter.renderer)).text


def test_a_renderer_gives_what_it_keeps_to_the_next_one_of_its_view(
    counted: tuple[WebSession, _CountedPage],
) -> None:
    session, page = counted

    for _ in range(2):  # the tab not shown keeps its state through a second free
        _show_pages(session, "first-inner", "second-inner")
        assert page.counter.renderer is None
        _show_pages(session, "counted")
        assert _shown_count(session, page.counter) == "2"

    page.tabs.current_index = 1
    assert _shown_count(session, page.tabs.counted.counter) == "2"


@pytest.mark.parametrize("counted", ["Gauge-2d"], indirect=True)
def test_a_page_is_freed_whatever_the_role_of_another_package_s_widget(
    counted: tuple[WebSession, _CountedPage],
) -> None:
    session, page = counted
    gauge_id = _widget_id(page.counter.renderer)
    assert gauge_id.endswith("-Gauge-2d")

    _show_pages(session, "first-inner", "second-inner")
    assert [view for view in _page_views(page) if view.renderer is not None] == []
    with pytest.raises(FreedWidgetError):
        session.handle_event(gauge_id, "click", {})
    _show_pages(session, "counted")

    assert _widget_id(page.counter.renderer) == gauge_id
    assert _shown_count(session, page.counter) == "2"


def test_a_page_is_freed_though_a_widget_fails_to_give_what_it_keeps(
    counted: tuple[WebSession, _CountedPage],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    session, page = counted

    def fail(_renderer: object) -> None:
        msg = "nothing to give"
        raise RuntimeError(msg)

    monkeypatch.setattr(_CounterRenderer, "kept_state", fail)
    with caplog.at_level(logging.ERROR, logger="COMPOSEUI"):
        _show_pages(session, "first-inner", "second-inner")

    assert [view for view in _page_views(page) if view.renderer is not None] == []
    assert "nothing to give" in caplog.text
    _show_pages(session, "counted")
    assert _shown_count(session, page.counter) == "0"


def test_a_session_keeps_nothing_of_a_view_replaced_while_its_page_was_freed(
    counted: tuple[WebSession, _CountedPage],
) -> None:
    session, page = counted
    _show_pages(session, "first-inner", "second-inner")
    old = page.tabs.counted.counter
    assert old is not None
    left = weakref.ref(old)
    new = copy.copy(old)  # with the number of the old one's id
    page.tabs.counted.counter = new
    del old

    _show_pages(session, "counted")
    assert left() is None  # nothing of it stays: neither the view nor what it kept
    page.tabs.current_index = 1
    assert _shown_count(session, new) == "0"


def test_a_view_that_replaces_one_freed_with_its_page_never_takes_its_id() -> None:
    """A tab still open on the page posts the id: the new field would take the old one's text."""
    main_view = LeftPagesMainView()
    slots = main_view.router.pipe.slots
    session = WebSession(main_view, kept_pages=2)
    assert slots.first is not None
    old_id = _widget_id(slots.first.renderer)
    _show_pages(session, "pump", "help")
    slots.first = InputView()

    _show_pages(session, "pipe")
    with pytest.raises(FreedWidgetError):
        session.handle_event(old_id, "input", {"value": "typed"})
    assert slots.first.text == ""
    session.close()


class _LeftPagesMachine(RuleBasedStateMachine):
    """A session that frees pages, whose app replaces, copies, moves and drops their views."""

    def __init__(self) -> None:
        super().__init__()
        main_view = LeftPagesMainView()
        self.router = main_view.router
        self.session = WebSession(main_view, kept_pages=2)
        #: the view of each id that the session ever had: kept, so that none takes its address
        self.named: dict[str, object] = {}
        pages = (self.router.pipe, self.router.pump)
        fields = [view for page in pages for view in (page.slots.first, page.slots.second)]
        #: the fields that the app has ever put somewhere
        self.fields = [view for view in (*fields, *self.router.pipe.notes.items) if view]
        pipe, inner = self.router.pipe, self.router.inner.router
        #: the views that stay in their field: their ids never change
        self.steady: dict[str, View] = {
            "name": pipe.name,
            "length": pipe.length,
            "size": pipe.look.size.size,
            "color": pipe.look.color.color,
            "first": inner.first.name,
            "second": inner.second.name,
            "third": inner.third.name,
        }
        self.first_ids: dict[str, list[str]] = {}

    @rule(route=st.sampled_from(["pipe", "pump", "inner", "help", "about"]))
    def show(self, route: str) -> None:
        _show_pages(self.session, route)

    @rule(route=st.sampled_from(["first-inner", "second-inner", "third-inner"]))
    def show_inner(self, route: str) -> None:
        self.router.inner.router.navigate(route)
        self.session.page_html()

    @rule(index=st.integers(0, 1))
    def show_tab(self, index: int) -> None:
        self.router.pipe.look.current_index = index
        self.session.page_html()

    def _field(self, kind: str, index: int) -> InputView:
        """Get a field new, put somewhere before, or a copy of one."""
        known = self.fields[index % len(self.fields)]
        if kind == "new":
            field = InputView()
        elif kind == "copy":
            field = copy.copy(known)  # with its renderer, if it has one
        else:
            field = known
        if all(field is not seen for seen in self.fields):
            self.fields.append(field)
        return field

    @rule(
        on_pipe=st.booleans(),
        is_first=st.booleans(),
        kind=st.sampled_from(["new", "copy", "known", "none"]),
        index=st.integers(0, 9),
    )
    def fill_slot(self, on_pipe: bool, is_first: bool, kind: str, index: int) -> None:
        slots = (self.router.pipe if on_pipe else self.router.pump).slots
        if slots.renderer is not None:
            return  # a container that is rendered refuses another view
        setattr(
            slots,
            "first" if is_first else "second",
            None if kind == "none" else self._field(kind, index),
        )

    @rule(
        on_pipe=st.booleans(),
        kind=st.sampled_from(["new", "copy", "known"]),
        index=st.integers(0, 9),
    )
    def add_note(self, on_pipe: bool, kind: str, index: int) -> None:
        notes = (self.router.pipe if on_pipe else self.router.pump).notes
        field = self._field(kind, index)
        if all(field is not note for note in notes.items):
            notes.items = [*notes.items, field]
        self.session.page_html()

    @rule(on_pipe=st.booleans())
    def drop_note(self, on_pipe: bool) -> None:
        notes = (self.router.pipe if on_pipe else self.router.pump).notes
        pages = (self.router.pipe, self.router.pump)
        shown = [
            view
            for page in pages
            for view in (page.slots.first, page.slots.second, *page.notes.items)
            if view is not None
        ]
        dropped = notes.items[:1]
        # a list drops the renderer of its view, which must then be nowhere else
        if any(
            sum(view is note or note.renderer is view.renderer is not None for view in shown) > 1
            for note in dropped
        ):
            return
        notes.items = notes.items[1:]
        self.session.page_html()

    @invariant()
    def an_id_names_one_view_for_ever(self) -> None:
        for widget_id, renderer in self.session.renderers.items():
            view = renderer._view  # noqa: SLF001 (what the id names)
            assert self.named.setdefault(widget_id, view) is view

    @invariant()
    def a_view_that_stays_in_its_field_keeps_its_ids(self) -> None:
        for name, view in self.steady.items():
            ids = _widget_ids(view)
            if len(ids) > 0:
                assert self.first_ids.setdefault(name, ids) == ids

    @invariant()
    def the_page_shown_acts_on_each_of_its_views(self) -> None:
        page = self.router.page(self.router.current_route)
        assert page is not None
        for view in _page_views(page):
            renderers = _own_renderers(view)
            assert len(renderers) > 0
            for renderer in renderers:
                assert self.session.renderers.get(renderer.widget_id) is renderer
                holder = renderer
                while holder.parent is not None:  # what disables it: none is freed
                    holder = holder.parent
                    assert self.session.renderers.get(holder.widget_id) is holder
                assert holder is self.router.renderer

    @override
    def teardown(self) -> None:
        self.session.close()


_LeftPagesMachine.TestCase.settings = settings(max_examples=60, stateful_step_count=25)
TestPagesFreedInAnyOrder = _LeftPagesMachine.TestCase
