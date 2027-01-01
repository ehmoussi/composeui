"""What every family needs, on the web."""

from __future__ import annotations

import asyncio
import re
import time
from contextlib import asynccontextmanager
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Literal, NamedTuple, Optional

import attrs
from typing_extensions import override

from composeui.core._views.navigation import address_of
from composeui.core.registry import RendererType
from composeui.core.renderer import RendererContainer
from composeui.core.view import Router
from composeui.webcore.webapplication import WebApplication
from tests.contracts.driver import check_worked, skip_unless_shown
from tests.webcore.support import _Browser, _element, _widget_id

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Mapping

    from starlette.testclient import TestClient

    from composeui.core.view import MainView, View


class WebBase:
    backend = RendererType.WEB

    def __init__(self) -> None:
        self._client: Optional[TestClient] = None
        self._main_view: Optional[MainView] = None
        #: what it posted, until the page is read again, which shows the values instead
        self._typed: Optional[dict[str, str]] = None

    @asynccontextmanager
    async def open(self, main_view: MainView) -> AsyncGenerator[None, None]:
        skip_unless_shown(main_view, self.backend)
        app = WebApplication(build_main_view=lambda: main_view)
        with _Browser(app.create_starlette_app()) as client:
            client.get("/")  # starts the session, which renders the view
            self._client = client
            self._main_view = main_view
            yield

    @asynccontextmanager
    async def by_code(self) -> AsyncGenerator[None, None]:
        yield  # a post is handled before its response: nothing waits
        self._typed = None  # the page shows what the app set, over the text typed

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        assert self._client is not None
        deadline = time.monotonic() + 10
        # a thread changes the session under its lock: read it after a request, which waits
        # for the lock, as the page's poller does
        self._client.get("/_composeui/jobs")
        while not condition() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
            self._client.get("/_composeui/jobs")
        assert condition()

    def _controls(self, view: View) -> list[_Control]:
        assert self._client is not None
        finder = _ControlFinder(_view_id(view))
        finder.feed(self._page())
        return finder.controls

    def tooltip(self, view: View, *, part: Literal["field", "label", "log"] = "field") -> str:
        renderer = view.renderer
        if isinstance(renderer, RendererContainer):
            renderer = renderer.get_renderer(part)
        return _element(self._page(), _widget_id(renderer)).attributes.get("title") or ""

    def row_label(self, view: View) -> Optional[str]:
        renderer = view.renderer
        assert isinstance(renderer, RendererContainer)  # a form row's
        label_id = _widget_id(renderer.get_renderer("label"))
        if "hidden" in _element(self._page(), label_id).attributes:
            return None
        return _element(self._page(), f"{label_id}-text").text

    async def tab_through(self, views: list[View]) -> list[View]:
        page = self._page()
        # a browser goes through the fields in the order of the page, but for a `tabindex` above 0
        assert re.search(r'tabindex="[1-9]', page) is None
        reached = sorted(views, key=lambda view: page.index(f'id="{_view_id(view)}"'))
        return reached[reached.index(views[0]) :]

    def _page(self) -> str:
        """Get the page at the address of the page it shows, as a reload does.

        An app with pages: at `/`, it would show the first page.
        """
        assert self._client is not None
        assert self._main_view is not None
        self._typed = None
        router = next(
            (view for view in self._main_view.children_views if isinstance(view, Router)), None
        )
        address = "/" if router is None else address_of(router.current_path, router.current_query)
        return str(self._client.get(address).text)

    def _tree(self, view: View) -> _Part:
        """Read the element of `view` in the page."""
        root = self._read(view).root
        assert root is not None
        return root

    def _read(self, view: View) -> _TreeReader:
        reader = _TreeReader(_view_id(view))
        reader.feed(self._page())
        return reader

    def _send(self, view: View, form: Mapping[str, str]) -> None:
        assert self._client is not None
        response = self._client.post(f"/_composeui/widget/{_widget_id(view.renderer)}", data=form)
        assert response.status_code == 200


@attrs.define
class _Part:
    """An element of the page, with its own text and the elements in it."""

    tag: str
    attributes: dict[str, Optional[str]]
    text: str = ""
    children: list[_Part] = attrs.Factory(list)
    all_text: str = ""  # with the text of the elements in it

    @property
    def classes(self) -> set[str]:
        return set((self.attributes.get("class") or "").split())

    @property
    def hides_its_parts(self) -> bool:
        is_collapsed = self.tag == "details" and "open" not in self.attributes
        # a retracted sidebar, which the style sheet hides (`app.css`)
        is_collapsed |= "data-retracted" in self.attributes
        return is_collapsed or "hidden" in self.attributes

    def walk(self) -> list[_Part]:
        """Get the elements in it, at any depth, in the order of the page."""
        return [part for child in self.children for part in (child, *child.walk())]


class _TreeReader(HTMLParser):
    """Read the element of an id, with those in it."""

    _VOID = frozenset({"input", "img", "br", "hr", "meta", "link", "source"})

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._around: list[_Part] = []  # the elements open around it
        self._open: list[_Part] = []  # the elements open, from it
        self.root: Optional[_Part] = None
        self.is_in_hidden = False  # whether an element around it hides it

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        part = _Part(tag, dict(attrs))
        if self._open:
            self._open[-1].children.append(part)
        elif self.root is None and part.attributes.get("id") == self._element_id:
            self.root = part
            self.is_in_hidden = any(around.hides_its_parts for around in self._around)
        else:
            if tag not in self._VOID and self.root is None:
                self._around.append(part)
            return
        if tag not in self._VOID:
            self._open.append(part)

    @override
    def handle_endtag(self, tag: str) -> None:
        if self._open:
            self._open.pop()
        elif self._around and self.root is None:
            self._around.pop()

    @override
    def handle_data(self, data: str) -> None:
        if self._open:
            self._open[-1].text += data
        for part in self._open:
            part.all_text += data


class _Control(NamedTuple):
    tag: str
    attributes: dict[str, Optional[str]]
    text: str  # its label: the text after it in its label, or in it
    depth: int  # the lists it is in, in the element: a tree node's depth


class _ControlFinder(HTMLParser):
    """Find the inputs, options and buttons in an element, each with its label."""

    _VOID = frozenset({"input", "img", "br", "hr", "meta", "link", "source"})

    def __init__(self, element_id: str) -> None:
        super().__init__()
        self._element_id = element_id
        self._open: list[str] = []  # the tags open in the element, from it
        self.controls: list[_Control] = []
        self._labeled: Optional[int] = None  # the control whose label the text is
        self._text: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attributes = dict(attrs)
        if not self._open and attributes.get("id") != self._element_id:
            return
        if tag in ("input", "option", "button"):
            self._finish()
            depth = self._open[1:].count("ul")  # the element's own list left out
            self.controls.append(_Control(tag, attributes, "", depth))
            self._labeled = len(self.controls) - 1
        if tag not in self._VOID:
            self._open.append(tag)

    @override
    def handle_endtag(self, tag: str) -> None:
        if not self._open:
            return
        if tag in ("label", "option", "button"):  # the end of a control's label
            self._finish()
        self._open.pop()

    @override
    def handle_data(self, data: str) -> None:
        if self._labeled is not None:
            self._text.append(data)

    def _finish(self) -> None:
        if self._labeled is not None:
            control = self.controls[self._labeled]
            self.controls[self._labeled] = control._replace(text="".join(self._text).strip())
        self._labeled, self._text = None, []


def _view_id(view: View) -> str:
    """Get the id of the widget of a view that the drivers work."""
    check_worked(view)
    return _widget_id(view.renderer)
