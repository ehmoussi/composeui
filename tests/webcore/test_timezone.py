"""Tests of the browser's time zone, which each session is built with (`MainView.time_zone`)."""

from __future__ import annotations

import datetime
import sys
from html import unescape
from typing import TYPE_CHECKING, Optional
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from typing_extensions import override

from composeui.core.application import WebSettings
from composeui.core.view import define_view
from composeui.webcore.rendertarget import TAB_QUERY
from composeui.webcore.timezone import TIME_ZONE_COOKIE
from composeui.webcore.webapplication import WebApplication
from examples.webhello import HelloMainView
from tests.links import LinksMainView
from tests.webcore.support import _action_id, _Browser, _HelloApp, _type_name

if TYPE_CHECKING:
    from pathlib import Path

#: what a browser sends for a page, and only for a page
_PAGE = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("America/New_York", ZoneInfo("America/New_York")),
        ("", None),  # a browser that knows none
        ("Mars/Olympus_Mons", None),
        ("America", None),  # a folder of time zones
        ("/etc/passwd", None),
        ("../../etc/passwd", None),
        ("A" * 5000, None),  # longer than a file's name can be
    ],
)
def test_a_session_takes_the_time_zone_of_its_browser_if_the_server_knows_it(
    name: str, expected: Optional[ZoneInfo]
) -> None:
    app = _HelloApp()
    with _Browser(app.create_starlette_app(), _PAGE) as browser:
        browser.get("/")  # the page that asks for it, with the app's own cookie
        browser.cookies.set(TIME_ZONE_COOKIE, name)
        page = browser.get("/")

    (main_view,) = app.session_views
    assert page.status_code == 200
    assert main_view.time_zone == expected


def test_a_browser_gives_its_time_zone_before_its_session_is_built() -> None:
    app = _HelloApp()
    with _Browser(app.create_starlette_app(), _PAGE) as browser:
        asked = browser.get("/")
        built = len(app.session_views)
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")  # as the page's script does
        shown = browser.get("/").text

    (main_view,) = app.session_views
    assert built == 0
    assert asked.headers["cache-control"] == "no-store"
    assert 'id="app"' in shown
    assert main_view.time_zone == ZoneInfo("Asia/Tokyo")


def test_a_client_that_asks_for_no_page_gets_the_app_at_once() -> None:
    """E.g. a script's check of the server, which runs no script of the page."""
    app = _HelloApp()
    with _Browser(app.create_starlette_app()) as client:
        page = client.get("/").text

    assert 'id="app"' in page
    assert [view.time_zone for view in app.session_views] == [None]


@pytest.mark.parametrize("per_tab", [False, True], ids=["per-browser", "per-tab"])
def test_a_browser_that_gives_no_time_zone_reaches_the_page_of_its_address(
    *, per_tab: bool
) -> None:
    """E.g. without scripts: the page that asks for the time zone names the app's address."""
    views: list[LinksMainView] = []

    class LinksApp(WebApplication[LinksMainView]):
        @override
        def setup_session(self, main_view: LinksMainView) -> None:
            views.append(main_view)

    app = LinksApp(build_main_view=LinksMainView, settings=WebSettings(session_per_tab=per_tab))
    with _Browser(app.create_starlette_app(), _PAGE) as browser:
        page = browser.get("/run?run=42&note=a%26b")
        # with a session per tab, the tab's address asks again
        for _ in range(1 + per_tab):
            assert 'id="app"' not in page.text
            page = browser.get(_address_without(page.text))

    (main_view,) = views
    assert 'id="app"' in page.text
    assert (TAB_QUERY in page.url.params) is per_tab
    assert main_view.time_zone is None
    assert main_view.router.current_query == {"run": "42", "note": "a&b"}  # nothing of ComposeUI's


@pytest.mark.parametrize("per_tab", [False, True], ids=["per-browser", "per-tab"])
def test_a_browser_whose_cookies_never_come_back_is_told_so_and_gets_no_session(
    *, per_tab: bool
) -> None:
    built: list[LinksMainView] = []

    def build_main_view() -> LinksMainView:
        built.append(LinksMainView())
        return built[-1]

    app = WebApplication(
        build_main_view=build_main_view, settings=WebSettings(session_per_tab=per_tab)
    )
    web = app.create_starlette_app()
    built.clear()  # what the app builds for itself as it starts
    with _Browser(web, _PAGE) as browser:
        asked = browser.get("/run?run=42&note=a%26b")
        browser.cookies.clear()
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")  # the script's cookie alone
        again = browser.get("/run?run=42&note=a%26b")
        browser.cookies.clear()
        told = browser.get(_address_without(again.text))
        built_before = len(built)
        # its link opens the app, once the browser keeps the cookies
        _, _, start = told.text.partition('<a class="btn btn-primary" href="')
        link = unescape(start.partition('"')[0])
        browser.get(link)
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")
        opened = browser.get(link)

    assert again.text == asked.text
    assert "This app needs cookies" in told.text
    assert told.headers["cache-control"] == "no-store"
    assert built_before == 0
    assert link == "/run?run=42&note=a%26b"
    assert 'id="app"' in opened.text


def test_a_browser_that_gives_its_time_zone_after_all_leaves_the_address_without() -> None:
    """E.g. its page reloaded after the server restarted, or it opened a link copied there."""
    app = _HelloApp()
    with _Browser(app.create_starlette_app(), _PAGE) as browser:
        address = _address_without(browser.get("/").text)
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")
        page = browser.get(address)

    (main_view,) = app.session_views
    assert page.url.path == "/"
    assert page.url.query == b""
    assert 'id="app"' in page.text
    assert main_view.time_zone == ZoneInfo("Asia/Tokyo")


def _address_without(page: str) -> str:
    """Get the address that the page asking for the time zone gives a browser without one."""
    _, _, start = page.partition('data-without-time-zone="')
    address, _, _ = start.partition('"')
    assert f'content="0;url={address}"' in page  # a browser without scripts goes there too
    return unescape(address)


@define_view
class _ClockMainView(HelloMainView):
    """The hello app, its name field filled with an hour of the user's clock as it is built."""

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        noon = datetime.datetime(2026, 7, 1, 12, tzinfo=datetime.timezone.utc)
        self.form.name.text = noon.astimezone(self.time_zone).strftime("%H:%M")


def test_new_shows_the_hours_of_the_browser_s_time_zone_again() -> None:
    views: list[_ClockMainView] = []

    class ClockApp(WebApplication[_ClockMainView]):
        @override
        def setup_session(self, main_view: _ClockMainView) -> None:
            views.append(main_view)

    app = ClockApp(build_main_view=_ClockMainView)
    with _Browser(app.create_starlette_app()) as browser:
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")
        browser.get("/")
        (main_view,) = views
        browser.post(
            f"/_composeui/widget/{_action_id(main_view.file_menu.new)}", data={"event": "triggered"}
        )

    assert main_view.form.name.text == "21:00"


def test_a_saved_session_that_a_poll_wakes_takes_the_time_zone_of_its_browser(
    tmp_path: Path,
) -> None:
    """Not only a page: any request of the session wakes it, built again."""
    settings = WebSettings(session_folder=tmp_path)
    first = _HelloApp(settings)
    with _Browser(first.create_starlette_app()) as browser:
        browser.cookies.set(TIME_ZONE_COOKIE, "Europe/Paris")
        browser.get("/")
        _type_name(browser, first.session_views[0], "Bob")
        cookie = browser.cookies["session"]

    second = _HelloApp(settings)
    with _Browser(second.create_starlette_app()) as browser:
        browser.cookies.set("session", cookie)
        browser.cookies.set(TIME_ZONE_COOKIE, "Asia/Tokyo")  # the user traveled since
        browser.get("/_composeui/jobs")

    (main_view,) = second.session_views
    assert main_view.form.name.text == "Bob"  # the session, not a new one
    assert main_view.time_zone == ZoneInfo("Asia/Tokyo")
