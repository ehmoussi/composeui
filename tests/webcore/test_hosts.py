"""Tests of the host check: another site's name pointed at the server reaches nothing of the app."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("starlette")
# Starlette's test client: httpx2, which needs Python 3.11, or httpx before it
pytest.importorskip("httpx2" if sys.version_info >= (3, 11) else "httpx")

from starlette.testclient import TestClient

from composeui.core.application import ALLOWED_HOSTS_VARIABLE, WebSettings
from composeui.webcore.hosts import LOG_INTERVAL, allowed_names, is_allowed_host
from tests.webcore.support import _Browser, _field_id, _HelloApp

if TYPE_CHECKING:
    from starlette.applications import Starlette

#: what the app's own page sends, from a page of the same name: the browser's view of a page
#: whose name now points at the server (DNS rebinding)
_SAME_ORIGIN = {"Sec-Fetch-Site": "same-origin", "Accept": "text/html"}


def test_a_request_for_another_site_s_name_reaches_no_session(
    app: _HelloApp, caplog: pytest.LogCaptureFixture
) -> None:
    """A page whose name now points at the server gets no page, and its posts change nothing."""
    web = app.create_starlette_app()
    with _Browser(web, headers={"Host": "127.0.0.1:8000"}) as user:
        user.get("/")
        (user_view,) = app.session_views
        field = f"/_composeui/widget/{_field_id(user_view.form.name)}"
        with (
            TestClient(web, headers={**_SAME_ORIGIN, "Host": "attacker.example:8000"}) as attacker,
            caplog.at_level(logging.WARNING, logger="COMPOSEUI"),
        ):
            responses = [
                attacker.get("/"),
                attacker.get("/"),
                attacker.post(field, data={"value": "x", "event": "input"}),
            ]

    assert [response.status_code for response in responses] == [400, 400, 400]
    assert "allowed_hosts" in responses[0].text  # what its administrator can do
    assert len(app.session_views) == 1  # no session built for the attacker's page
    assert user_view.form.name.text == ""
    # once in a while: the log tells which name to add, and an attack doesn't fill it
    (refusal,) = [
        record.getMessage() for record in caplog.records if "Refused" in record.getMessage()
    ]
    assert "'attacker.example'" in refusal  # the name to add, without its port


def test_the_log_names_a_refusal_once_in_a_while(
    app: _HelloApp, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scan of many names doesn't fill the log, and a later refusal is still logged."""
    now = [100.0]
    monkeypatch.setattr("composeui.webcore.hosts.time.monotonic", lambda: now[0])
    with (
        TestClient(app.create_starlette_app()) as client,
        caplog.at_level(logging.WARNING, logger="COMPOSEUI"),
    ):
        client.get("/", headers={"Host": "localhost:80@attacker.example"})
        client.get("/", headers={"Host": "scan.example"})  # within the interval: not logged
        now[0] += LOG_INTERVAL
        client.get("/", headers={"Host": "mypc:8000"})

    assert [record.getMessage() for record in caplog.records] == [
        "Refused a request without a valid Host header: 'localhost:80@attacker.example'",
        "Refused a request for the host name 'mypc': add it to WebSettings(allowed_hosts=...)"
        " or to COMPOSEUI_ALLOWED_HOSTS if the users open the app at that name",
    ]


@pytest.mark.parametrize(
    "host",
    ["localhost:8000", "LocalHost", "127.0.0.1:8000", "[::1]:8000", "192.168.1.10", "10.0.0.2:80"],
)
def test_localhost_and_ip_addresses_are_served_without_a_list(app: _HelloApp, host: str) -> None:
    """No site can point them elsewhere: a server opened at one, e.g. on a network, just works."""
    with _Browser(app.create_starlette_app(), headers={"Host": host}) as browser:
        page = browser.get("/")

    assert page.status_code == 200
    assert len(app.session_views) == 1


def test_the_names_of_the_settings_and_the_variable_are_served_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deployment adds its domain where the server runs, and keeps the app's own names."""
    monkeypatch.setenv(ALLOWED_HOSTS_VARIABLE, " app.example.org, staging.example.org ")
    app = _HelloApp(WebSettings(allowed_hosts=("Intranet.example.org",)))
    hosts = [
        "app.example.org",
        "STAGING.example.org:443",
        "intranet.example.org.",  # the same name, written whole
        "other.example.org",
        "app.example.org.attacker.example",
    ]
    with _Browser(app.create_starlette_app()) as browser:
        statuses = [browser.get("/", headers={"Host": host}).status_code for host in hosts]

    assert statuses == [200, 200, 200, 400, 400]


def test_a_star_serves_every_name() -> None:
    app = _HelloApp(WebSettings(allowed_hosts=("*",)))
    with _Browser(app.create_starlette_app(), headers={"Host": "attacker.example"}) as browser:
        assert browser.get("/").status_code == 200


@pytest.mark.parametrize(
    ("host", "is_allowed"),
    [
        ("app.example.org:8443", True),
        ("[::1]", True),
        (None, False),  # an HTTP/1.0 request names no host
        ("", False),
        ("localhost:8000@attacker.example", False),  # a port of digits only
        ("localhost:", False),
        ("[::1", False),
        ("[attacker.example]:8000", False),  # brackets hold an address only
        ("[localhost]:8000", False),
        ("[fe80::1%eth0]:8000", False),  # an address's zone, which a browser never sends
        ("localhost..", False),  # one final dot only: the name written whole
        ("app.example.org..", False),
        ("[::1]attacker.example", False),
        ("::1", False),  # an IPv6 address without its brackets: a name, empty
        ("localhost.attacker.example", False),
        ("127.0.0.1.attacker.example", False),
    ],
)
def test_a_host_is_allowed_only_when_its_whole_value_names_an_allowed_server(
    host: str | None, *, is_allowed: bool
) -> None:
    """A value that mixes a served name with another site's is refused, never read in part."""
    assert is_allowed_host(host, allowed_names(["app.example.org"])) is is_allowed


@pytest.mark.parametrize(
    "name",
    [
        "https://app.example.org",
        "app.example.org:443",
        "app.example.org/",
        "",
        "[::1]",
        "a b",
        "*.example.org",  # no wildcard but the whole "*"
        "bücher.example",  # in its ASCII form: xn--bcher-kva.example
    ],
)
def test_an_allowed_host_that_isn_t_a_name_is_refused(name: str) -> None:
    """A typo would leave the name out, unnoticed until its users get refused."""
    with pytest.raises(ValueError, match=r"allowed_hosts has .* isn't a host name"):
        WebSettings(allowed_hosts=(name,))


def test_a_variable_that_names_no_host_stops_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """As it starts, before any user is refused: a ``--reload`` server's processes inherit it."""
    monkeypatch.setenv(ALLOWED_HOSTS_VARIABLE, "app.example.org,app.example.org:443")
    with pytest.raises(ValueError, match=f"{ALLOWED_HOSTS_VARIABLE} has 'app.example.org:443'"):
        _HelloApp()


def test_a_value_that_isn_t_text_is_refused() -> None:
    with pytest.raises(TypeError, match="has None, which isn't a host name's text"):
        WebSettings(allowed_hosts=(None,))  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]


def test_the_name_that_the_server_serves_on_is_served(monkeypatch: pytest.MonkeyPatch) -> None:
    """``--host mypc.lan`` serves the name that its users then open, without a list."""
    monkeypatch.setattr("sys.argv", ["webhello", "--host", "mypc.lan"])
    served: list[Starlette] = []
    # the server itself is out of scope: keep the app it would serve
    monkeypatch.setattr(
        "composeui.webcore.webapplication.uvicorn.run", lambda app, **_: served.append(app)
    )
    _HelloApp().run()

    with _Browser(served[0]) as browser:
        statuses = [
            browser.get("/", headers={"Host": host}).status_code
            for host in ["mypc.lan:8000", "other.lan:8000"]
        ]
    assert statuses == [200, 400]


def test_one_name_given_alone_is_refused_rather_than_read_as_its_letters() -> None:
    with pytest.raises(TypeError, match=r"a tuple of names, such as \('app.example.org',\)"):
        WebSettings(allowed_hosts="app.example.org")  # a str is an iterable of names for a type
