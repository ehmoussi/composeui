"""The tools of the web, with Starlette's test client: no browser, so no JavaScript runs."""

from __future__ import annotations

from contextlib import asynccontextmanager
from html.parser import HTMLParser
from http import HTTPStatus
from typing import TYPE_CHECKING, ClassVar

import attrs
from starlette.testclient import TestClient
from typing_extensions import override

from composeui.core.registry import RendererType
from composeui.testing.base import Tools
from composeui.webcore.changes import collect_dirty
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import WebRenderer, render_dirty

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Mapping

    import pytest
    from starlette.types import ASGIApp

    from composeui.core.view import MainView

__all__ = ["Element", "WebTools"]

#: the elements of HTML that have no end tag
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


@attrs.define
class Element:
    """An element of the page, with its text and the elements in it."""

    tag: str
    attributes: dict[str, str | None]
    text: str = ""
    descendants: list[Element] = attrs.Factory(list)


class PageClient(TestClient):
    """A client sending what a browser does from the app's own page: where it comes from.

    Without `Sec-Fetch-Site` (or `Origin`), every POST would be refused as cross-origin.
    """

    def __init__(self, app: ASGIApp, headers: Mapping[str, str] | None = None) -> None:
        super().__init__(
            app,
            base_url="http://127.0.0.1",
            headers={"Sec-Fetch-Site": "same-origin", **(headers or {})},
        )


class WebTools(Tools):
    """Shows a view in a page, reads its HTML and posts what the page's script would.

    No browser runs: for what a script does, write a test with Playwright.
    """

    backend: ClassVar[RendererType] = RendererType.WEB

    def __init__(self, request: pytest.FixtureRequest) -> None:
        super().__init__(request)
        self._client: TestClient | None = None

    @property
    def client(self) -> TestClient:
        """The client of the app shown."""
        assert self._client is not None, "open a view first"
        return self._client

    async def send(self, **fields: str) -> None:
        """Post `fields` for the widget, as its element does, such as `event` and `value`.

        The app must take them, or refuse them while the view is disabled.
        """
        assert self._view is not None
        response = self.client.post(f"/_composeui/widget/{self._widget_id()}", data=fields)
        refused = HTTPStatus.BAD_REQUEST
        expected = HTTPStatus.OK if self._view.is_enabled else refused
        assert response.status_code == expected, f"the app's answer to {fields}"

    @override
    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        before = self.widget()
        with collect_dirty() as dirty:
            yield
        # before `widget` reads the page, which takes what a script's widget has left to send
        answer = render_dirty(dirty)
        if self.widget() != before:
            self._check_sent(answer)

    @override
    def widget(self) -> Element:
        element = find_element(self.client.get("/").text, self._widget_id())
        assert element is not None, "the page doesn't have the widget's element"
        return element

    def _check_sent(self, answer: str) -> None:
        """Check that `answer` has the widget or a part of it: `widget` reads the page again.

        Not after the user's change, which a script can show without the server.
        """
        widget = self.widget()
        ids = [part.attributes.get("id") for part in (widget, *widget.descendants)]
        assert any(name and find_element(answer, name) for name in ids), (
            "the widget changes, but the page shown isn't sent it: call `_mark_dirty` for the field"
        )

    def _widget_id(self) -> str:
        assert self._view is not None
        assert isinstance(self._view.renderer, WebRenderer)
        return self._view.renderer.widget_id

    @override
    @asynccontextmanager
    async def _open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        app = WebApplication(build_main_view=lambda: main_view).create_starlette_app()
        with PageClient(app) as client:
            client.get("/")  # starts the session, which renders the view
            self._client = client
            self._main_view = main_view
            yield


def find_element(page: str, element_id: str) -> Element | None:
    """Get the element of `page` with this id, its texts unescaped; None without one."""
    finder = _ElementFinder(element_id)
    finder.feed(str(page))  # a `Markup` would escape the texts again as they are joined
    finder.close()
    return finder.found


class _ElementFinder(HTMLParser):
    """Find the element of an id, with those in it."""

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._id = element_id
        #: the element found and those open in it, from the outside
        self._open: list[Element] = []
        self.found: Element | None = None

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = Element(tag, dict(attrs))
        for container in self._open:
            container.descendants.append(element)
        if self.found is None and element.attributes.get("id") == self._id:
            self.found = element
        elif self._open == []:
            return
        if tag not in _VOID_TAGS:
            self._open.append(element)

    @override
    def handle_endtag(self, tag: str) -> None:
        # HTML lets an author leave out some end tags, such as an option's: it ends with its list
        tags = [element.tag for element in self._open]
        if tag in tags:
            del self._open[len(tags) - 1 - tags[::-1].index(tag) :]

    @override
    def handle_data(self, data: str) -> None:
        for element in self._open:
            element.text += data
