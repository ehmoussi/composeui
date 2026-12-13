"""Tests of the answers to a page of an older version, whose addresses the server dropped."""

from __future__ import annotations

import html as html_lib
import re
import sys

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from typing import TYPE_CHECKING

from composeui.webcore.page import PAGE_VERSION, VERSION_HEADER
from tests.webcore.support import _Browser

if TYPE_CHECKING:
    from starlette.testclient import TestClient

    from tests.webcore.support import _HelloApp

#: what htmx sends from a page before this version: its addresses had no `/_composeui`
_OLDER_HTMX = {"HX-Request": "true"}
#: a form's post that the browser follows, such as Save's
_NAVIGATION = {"Sec-Fetch-Mode": "navigate"}


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param(_OLDER_HTMX, id="htmx of a page naming no version"),
        pytest.param({**_OLDER_HTMX, VERSION_HEADER: "older"}, id="htmx of another version"),
        pytest.param({VERSION_HEADER: "older"}, id="a script's fetch of another version"),
    ],
)
@pytest.mark.parametrize(
    ("method", "address"),
    [
        ("POST", "/widget/cui-1-input"),  # an address of 0.4, before `/_composeui`
        ("GET", "/jobs"),  # a page's address now: no such page
        ("POST", "/_composeui/jobs"),  # served, not for this method
    ],
)
def test_a_page_of_another_version_reloads_where_its_address_is_gone(
    client: TestClient, headers: dict[str, str], method: str, address: str
) -> None:
    answer = client.request(method, address, headers=headers)

    assert answer.status_code == 200
    assert answer.headers["hx-refresh"] == "true"
    assert answer.headers["x-composeui-stale"] == "true"  # each request of the page gets it
    assert answer.headers["x-composeui-reloaded"] == "updated"  # the reloaded page says so
    assert answer.text == ""


def test_the_reloaded_page_shows_the_session_that_the_older_page_s_request_made(
    app: _HelloApp,
) -> None:
    with _Browser(app.create_starlette_app()) as browser:
        # a cookie of no session, e.g. before the upgrade: the address of a page makes one
        answer = browser.get("/jobs", headers=_OLDER_HTMX)
        browser.get("/")  # the reload

    assert answer.headers["hx-refresh"] == "true"
    # its cookie came with the reload's answer: no second session, left to expire
    assert len(app.session_views) == 1


@pytest.mark.parametrize(
    "headers",
    [
        # a page of this version: a reload would come back to the same address, in a loop
        pytest.param({**_OLDER_HTMX, VERSION_HEADER: PAGE_VERSION}, id="htmx of this version"),
        pytest.param({VERSION_HEADER: PAGE_VERSION}, id="a script's fetch of this version"),
        # the browser's own, such as `/favicon.ico`: no page to reload
        pytest.param({}, id="no page's request"),
    ],
)
def test_a_request_of_no_older_page_keeps_its_not_found(
    client: TestClient, headers: dict[str, str]
) -> None:
    answer = client.get("/favicon.ico", headers=headers)

    assert answer.status_code == 404
    assert "hx-refresh" not in answer.headers


@pytest.mark.parametrize(
    ("referer", "link"),
    [
        ("http://testserver/results?tab=2", "/results"),  # its page, without the query
        ("http://other.example/results", "/"),  # another site's page: never a way out
        ("http://testserver//other.example/x", "/"),  # another host's address for a browser
        (None, "/"),
    ],
)
def test_an_older_page_s_save_says_the_study_was_not_saved_in_the_app_s_look(
    app: _HelloApp, referer: str | None, link: str
) -> None:
    # the server's language (`--language`): the notice has no session to take one from
    app.main_view.set_language("fr")
    headers = _NAVIGATION if referer is None else {**_NAVIGATION, "Referer": referer}
    with _Browser(app.create_starlette_app()) as browser:
        # Save of a page of 0.4, which a browser follows: a page like the app's would look saved
        answer = browser.post("/state/download", headers=headers)

    assert answer.status_code == 409
    assert "content-disposition" not in answer.headers
    html = html_lib.unescape(answer.text)
    assert f"<title>{app.main_view.title}</title>" in html
    assert "L'application a été mise à jour" in html
    assert "Votre étude n'a pas été enregistrée." in html
    assert re.findall(r'<a [^>]*href="([^"]*)">([^<]*)</a>', html) == [
        (link, "Revenir à l'application")
    ]
