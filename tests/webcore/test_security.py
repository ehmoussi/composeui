"""Tests of the web backend's defenses: a post's origin, the headers, another session."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from starlette.testclient import TestClient

from composeui.core.application import WebSettings
from composeui.core.view import (
    StreamContent,
)
from composeui.webcore.headers import POLICY
from composeui.webcore.icons import icon_url
from composeui.webcore.page import (
    NOT_FOUND_HEADER,
    SESSION_TAG_FIELD,
    SESSION_TAG_HEADER,
    TAB_HEADER,
)
from composeui.webcore.rendertarget import TAB_QUERY

if TYPE_CHECKING:
    from pathlib import Path
    from typing import BinaryIO


from tests.webcore.support import (
    LOCAL_SERVER,
    _action_id,
    _Browser,
    _count,
    _element,
    _field_id,
    _HelloApp,
    _open_tab,
    _type_name,
)


def test_a_browser_cannot_reach_another_sessions_widgets(app: _HelloApp) -> None:
    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as mallory:
        alice.get("/")
        mallory.get("/")
        alice_view, mallory_view = app.session_views

        # widget ids are the same in each session: they only resolve in the poster's own
        alice_field = _field_id(alice_view.form.name)
        assert _field_id(mallory_view.form.name) == alice_field
        response = mallory.post(
            f"/_composeui/widget/{alice_field}", data={"value": "x", "event": "input"}
        )

        assert response.status_code == 200
        assert (alice_view.form.name.text, mallory_view.form.name.text) == ("", "x")
        # while the very same id still works for its own session
        _type_name(alice, alice_view, "Alice")
        assert alice_view.form.name.text == "Alice"


def test_a_tab_s_address_opens_its_session_in_its_own_browser_only() -> None:
    """With a session per tab, the session's id is in the address, which may be seen.

    E.g. copied to a colleague, or in a proxy's log: it opens nothing without the cookie.
    """
    app = _HelloApp(WebSettings(session_per_tab=True))
    web = app.create_starlette_app()
    with _Browser(web) as alice, _Browser(web) as mallory, _Browser(web) as stranger:
        address, tab = _open_tab(alice)
        alice_view = app.session_views[0]
        _type_name(alice, alice_view, "Alice", tab)

        page = mallory.get(address)
        posted = mallory.post(
            f"/_composeui/widget/{_field_id(alice_view.form.name)}",
            data={"value": "x", "event": "input"},
            headers={TAB_HEADER: tab},
        )
        state = mallory.get(f"/_composeui/state?{TAB_QUERY}={tab}", follow_redirects=False)
        # not entered: a browser without a cookie, whose request builds no session
        stranger_posted = stranger.post(
            f"/_composeui/widget/{_field_id(alice_view.form.name)}",
            data={"value": "x", "event": "input"},
            headers={TAB_HEADER: tab},
        )

    assert page.url.params[TAB_QUERY] != tab  # a session of its own
    assert 'value="Alice"' not in page.text
    assert posted.headers["hx-refresh"] == "true"
    assert state.status_code == 303  # no study to download: sent to a page of its own
    assert stranger_posted.headers["hx-refresh"] == "true"
    assert "set-cookie" not in stranger_posted.headers  # a page's load makes the browser's id
    assert alice_view.form.name.text == "Alice"


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        # same site, not same origin: another port on localhost, a sibling subdomain
        {"Sec-Fetch-Site": "same-site"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "http://evil.example"},
        {"Origin": "http://127.0.0.1:9000"},
        {"Origin": "null"},  # e.g. a sandboxed frame
        {"Referer": "http://evil.example/page"},
        {},  # nothing proves where it comes from
    ],
)
def test_a_post_from_another_origin_is_refused(app: _HelloApp, headers: dict[str, str]) -> None:
    with TestClient(app.create_starlette_app(), base_url=LOCAL_SERVER) as browser:
        browser.get("/")  # the session's cookie, which the browser sends along anyway
        (main_view,) = app.session_views
        save = main_view.file_menu.save
        saved = _count(save.triggered)
        field_id = _field_id(main_view.form.name)

        responses = [
            browser.post(
                f"/_composeui/widget/{field_id}",
                data={"value": "x", "event": "input"},
                headers=headers,
            ),
            browser.post(
                "/_composeui/state/download", data={"trigger": _action_id(save)}, headers=headers
            ),
            browser.post("/_composeui/state", files={"file": ("s.hello", b"{}")}, headers=headers),
            browser.post(
                f"/_composeui/widget/{field_id}/file",
                files={"file": ("a.txt", b"a")},
                headers=headers,
            ),
            browser.post("/_composeui/log-out", headers=headers),
        ]

    assert [response.status_code for response in responses] == [403, 403, 403, 403, 403]
    assert main_view.form.name.text == ""
    assert saved == []


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "same-origin"},
        # older browsers: no Fetch Metadata, but the request's origin
        {"Origin": LOCAL_SERVER},
        {"Referer": f"{LOCAL_SERVER}/"},
    ],
)
def test_a_post_from_the_app_s_own_page_is_served(app: _HelloApp, headers: dict[str, str]) -> None:
    with TestClient(app.create_starlette_app(), base_url=LOCAL_SERVER) as browser:
        browser.get("/")
        (session_view,) = app.session_views

        response = browser.post(
            f"/_composeui/widget/{_field_id(session_view.form.name)}",
            data={"value": "Ada", "event": "input"},
            headers=headers,
        )

    assert response.status_code == 200
    assert session_view.form.name.text == "Ada"


def test_the_session_cookie_stays_off_cross_site_posts_and_away_from_scripts(
    app: _HelloApp,
) -> None:
    """A cross-site post carries no cookie, a page's script can't read it, no subdomain gets it."""
    with _Browser(app.create_starlette_app()) as browser:
        cookie = browser.get("/").headers["set-cookie"]

    attributes: dict[str, str] = {}
    for part in cookie.split(";")[1:]:
        name, _, value = part.strip().lower().partition("=")
        attributes[name] = value
    assert attributes["samesite"] in {"lax", "strict"}
    assert "httponly" in attributes
    assert "domain" not in attributes


def test_every_response_carries_the_security_headers(app: _HelloApp, tmp_path: Path) -> None:
    """Another site's frame would get the user's clicks past the origin check."""
    icon = tmp_path / "logo.svg"
    icon.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    icon_address = icon_url(str(icon))
    assert icon_address is not None
    with _Browser(app.create_starlette_app()) as browser:
        # before its session: the page that asks the browser for its time zone
        responses = [browser.get("/", headers={"Accept": "text/html"}), browser.get("/")]
        (main_view,) = app.session_views
        responses += [
            browser.get(f"/_composeui/widget/{_field_id(main_view.form.name)}"),
            browser.get("/_composeui/state"),
            browser.get("/_composeui/static/htmx.min.js"),
            browser.get(icon_address),  # with a policy of its own
            browser.get("/_composeui/widget/any/picture"),  # with a policy of its own once found
            browser.get("/_composeui/reload?instance=any"),  # only a `--reload` server's
            # a page of an older session, which can't follow other sessions: a notice
            browser.get("/_composeui/jobs?follow", headers={SESSION_TAG_HEADER: "older"}),
            browser.get("/_composeui/events", headers={SESSION_TAG_HEADER: "older"}),  # no stream
            browser.get("/_composeui/download/any"),  # no such file
            browser.get("/_composeui/style/theme.css"),  # no theme
            browser.get("/_composeui/style/files/studio.css"),  # no style folder
            browser.get("/_composeui/widget-files/tests_knob.knob/knob.js"),
            browser.get("/_composeui/widget-files/tests_knob.knob/knob.css"),  # its own policy
            browser.post("/_composeui/state", headers={"Sec-Fetch-Site": "cross-site"}),  # refused
            browser.get("/", headers={"Host": "attacker.example"}),  # another site's name: refused
            # a page of an ended session: a page that says its study wasn't saved
            browser.post("/_composeui/state/download", data={SESSION_TAG_FIELD: "ended"}),
            # a page of an older version, at an address gone: it reloads
            browser.post("/widget/any", headers={"HX-Request": "true"}),
        ]

        def fails(_sink: BinaryIO) -> None:
            msg = "source gone"
            raise ValueError(msg)

        # streamed as written, or failed before its first bytes
        main_view.download("rows.csv", StreamContent(lambda sink: sink.write(b"a,b\n")))
        main_view.download("failed.csv", StreamContent(fails))
        written, failed = [
            a["href"] or ""
            for tag, a in _element(browser.get("/").text, "cui-downloads").descendants
            if tag == "a"
        ]
        streamed = [browser.head(written), browser.get(written), browser.get(failed)]
        responses += streamed
        # a new tab's redirect to a page the app opens: no `Referer` reaches that page
        main_view.open_url("https://example.org/help")
        (tab,) = [
            a["href"] or ""
            for tag, a in _element(browser.get("/").text, "cui-downloads").descendants
            if tag == "a"
        ]
        opened = browser.get(tab, follow_redirects=False)
        responses.append(opened)

    assert opened.status_code == 303

    assert [response.status_code for response in streamed] == [200, 200, 500]

    for response in responses:
        assert response.headers["x-frame-options"] == "DENY"
        assert POLICY in response.headers.get_list("content-security-policy")
        assert response.headers.get_list("x-content-type-options") == ["nosniff"]
        assert response.headers["referrer-policy"] == "same-origin"
        # a page takes a 404 without it for a proxy's, whose server is gone
        assert (NOT_FOUND_HEADER in response.headers) == (response.status_code == 404)
    assert any(response.status_code == 404 for response in responses)
