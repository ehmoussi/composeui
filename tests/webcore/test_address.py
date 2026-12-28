"""Tests of the page's address, which holds what its views show (`address_views`)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Generic, TypeVar

import pytest
from typing_extensions import override

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from composeui.core.view import MainView
from composeui.webcore.order import LOST_HEADER, PAGE_HEADER, SHOWN_HEADER
from composeui.webcore.timezone import TIME_ZONE_COOKIE, WITHOUT_TIME_ZONE_QUERY
from composeui.webcore.webapplication import WebApplication
from tests.addressed import EventsMainView, EveryAddressedMainView, LateMainView
from tests.webcore.support import _Browser, _widget_id

if TYPE_CHECKING:
    if sys.version_info >= (3, 11):
        import httpx2 as httpx
    else:
        import httpx
    from starlette.testclient import TestClient

    from composeui.core.view import View

MainViewT = TypeVar("MainViewT", bound=MainView)

#: the header that gives the page the address of the same page
_ADDRESS = "X-ComposeUI-Address"


class _App(WebApplication[MainViewT], Generic[MainViewT]):
    """Keeps each session's main view."""

    def __init__(self, main_view_type: type[MainViewT]) -> None:
        super().__init__(build_main_view=main_view_type)
        self.views: list[MainViewT] = []

    @override
    def setup_session(self, main_view: MainViewT) -> None:
        self.views.append(main_view)


def _change(client: TestClient, view: View, value: str) -> httpx.Response:
    widget = _widget_id(view.renderer)
    response: httpx.Response = client.post(
        f"/_composeui/widget/{widget}",
        # a choice posts its value under its id, a field under "value"
        data={"event": "change", widget: value, "value": value},
    )
    assert response.status_code == 200
    return response


def test_a_choice_goes_in_the_address_which_opens_it_in_another_session() -> None:
    app = _App(EventsMainView)
    starlette_app = app.create_starlette_app()
    with _Browser(starlette_app) as alice, _Browser(starlette_app) as bob:
        alice.get("/")
        response = _change(alice, app.views[0].pages.events.kind, "volcano")
        assert response.headers[_ADDRESS] == "/events?kind=volcano"
        assert "HX-Push-Url" not in response.headers
        assert "HX-Replace-Url" not in response.headers
        # the same choice again: the address has it
        assert _ADDRESS not in _change(alice, app.views[0].pages.events.kind, "volcano").headers

        assert bob.get("/events?kind=volcano&run=4").status_code == 200
        events = app.views[1].pages
        assert events.events.kind.value == "volcano"
        assert events.current_query == {"run": "4"}
        assert not app.views[1].has_unsaved_changes()
        response = _change(bob, events.events.kind, "tectonic")
        assert response.headers[_ADDRESS] == "/events?run=4&kind=tectonic"


def test_the_address_of_an_app_without_pages_opens_its_views() -> None:
    app = _App(EveryAddressedMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/?kind=volcano&place=Etna&number=x&unknown=1")
        (main_view,) = app.views
        assert (main_view.kind.value, main_view.place.text) == ("volcano", "Etna")
        assert main_view.number.value == 3
        assert not main_view.has_unsaved_changes()

        client.get("/")  # a new tab at the app's plain address: the views stay
        assert main_view.kind.value == "volcano"

        response = _change(client, main_view.kind, "all")
        assert response.headers[_ADDRESS] == "/?place=Etna"
        response = _change(client, main_view.place, "Lima")
        assert response.headers[_ADDRESS] == "/?place=Lima"
        response = _change(client, main_view.place, "")
        assert response.headers[_ADDRESS] == "/"


def test_a_page_s_link_adds_an_entry_with_the_views_of_its_query() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/help")
        (main_view,) = app.views
        assert 'href="/events?kind=volcano&amp;run=4"' in client.get("/help").text
        link = _widget_id(main_view.pages.help.volcanoes.renderer)

        response = client.post(
            f"/_composeui/widget/{link}",
            data={"event": "click", "text": "Volcanoes", "address": "/events?kind=volcano&run=4"},
        )

        assert response.headers["HX-Push-Url"] == "/events?run=4&kind=volcano"
        assert _ADDRESS not in response.headers


def test_a_link_on_its_own_page_that_only_sets_views_adds_an_entry() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/events")
        (main_view,) = app.views
        main_view.pages.navigate("events", {"kind": "volcano"})
        response = client.get("/_composeui/jobs")
        assert response.headers["HX-Push-Url"] == "/events?kind=volcano"
        assert _ADDRESS not in response.headers


def test_an_opened_address_sets_the_main_view_s_views_back_to_their_start_too() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/events")
        (main_view,) = app.views
        _change(client, main_view.year, "2020")
        assert main_view.year.value == 2020
        client.get("/events?kind=volcano")  # someone else's link, whose page shows every year
        assert main_view.year.value is None


def test_the_address_of_a_lost_answer_comes_again_without_an_entry() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.headers[PAGE_HEADER] = "0123456789abcdef0123456789abcdef"
        client.get("/events")
        _change(client, app.views[0].pages.events.kind, "volcano")
        response = client.get("/_composeui/jobs", headers={SHOWN_HEADER: "1", LOST_HEADER: "1"})
        assert response.headers["HX-Replace-Url"] == "/events?kind=volcano"
        assert "HX-Push-Url" not in response.headers


def test_a_value_that_waits_stays_in_the_address_until_its_choices_come() -> None:
    app = _App(LateMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/?kind=volcano&kinds=volcano&depths=5.0..&table.sort=-depth")
        (main_view,) = app.views
        assert main_view.kind.value is None

        main_view.fill()  # as a job's callback does

        response = client.get("/_composeui/jobs")
        assert _ADDRESS not in response.headers  # the same address: the value came
        assert main_view.kind.value == "volcano"
        assert main_view.table.sort_descending


def test_a_page_loaded_without_its_views_goes_to_the_address_that_holds_them() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/events")
        (main_view,) = app.views
        _change(client, main_view.pages.events.kind, "volcano")

        # a bookmark, or a new tab: its copy must show what it shows
        response = client.get("/events", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/events?kind=volcano"
        assert client.get("/").url.query == b"kind=volcano"
        # one that names a view is opened as it is, a value that it can't take included
        assert client.get("/events?kind=gone", follow_redirects=False).status_code == 200
        assert main_view.pages.events.kind.value == "all"


def test_a_page_without_a_time_zone_keeps_its_address() -> None:
    app = _App(EventsMainView)
    with _Browser(app.create_starlette_app()) as client:
        client.get("/events?kind=volcano")
        client.cookies.delete(TIME_ZONE_COOKIE)
        response = client.get(f"/events?{WITHOUT_TIME_ZONE_QUERY}=1", follow_redirects=False)
        assert response.status_code == 200
