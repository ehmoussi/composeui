"""The Textual renderer base and shared thread and mount helpers."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import itertools
import sys
import threading
from abc import abstractmethod
from collections import deque
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar, cast

from textual import message_pump
from textual.app import App
from textual.content import Content
from textual.message import Message
from textual.types import NoActiveAppError
from textual.widget import Widget
from typing_extensions import override

from composeui.core._views.base import _RefusingInput
from composeui.core.renderer import (
    USE_FIELDS,
    GivenBackError,
    NoRenderedObjectError,
    Renderer,
    RendererContainer,
    ViewLike,
)
from composeui.core.view import EnlargeMixin, FormRowView, View
from composeui.textualcore.widgets.composeenlarge import Enlargeable, put_back_inside

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from textual.widget import AwaitMount


__all__ = ["TextualWidgetRenderer"]

TView = TypeVar("TView", bound=ViewLike)


TWidget = TypeVar("TWidget", bound="Widget")


def _app_of(widget: Widget) -> App[Any] | None:
    """Get the app running `widget`, or None before it is mounted."""
    try:
        return widget.app
    except NoActiveAppError:
        return None


def _call_on_app_thread(app: App[Any] | None, callback: Callable[[], None]) -> None:
    """Marshal `callback` onto the thread running `app`'s event loop.

    `App.call_from_thread` raises `RuntimeError` both when the app isn't running yet
    and when it's called from the app's own thread (nothing to marshal in either
    case). Both fall back to calling directly, matching `Renderer`'s default. A
    `RuntimeError` of the callback itself goes to the caller: it never runs twice.
    """
    if app is None:
        callback()
        return
    started = False

    def run() -> None:
        nonlocal started
        started = True
        callback()

    try:
        app.call_from_thread(run)
    except RuntimeError:
        if started:
            raise
        callback()


@functools.cache
def _own_messages(widget_type: type[Widget]) -> tuple[type[Message], ...]:
    """Get the messages that the class of a widget and its bases define, such as `Input.Changed`.

    Not those of `Widget`, which every widget shares. Textual blocks a message by its exact class.
    """
    owners = (base for base in widget_type.__mro__ if base not in Widget.__mro__)
    found = {
        value: None  # each once, in order
        for owner in owners
        for value in vars(owner).values()
        if isinstance(value, type) and issubclass(value, Message)
    }
    return tuple(found)


@functools.cache
def _draws_our_widget(renderer_type: type[Renderer[Any, Any]]) -> bool:
    """Tell whether a renderer is one of ComposeUI's, or an app's subclass of one."""
    return any(
        base.__module__.startswith("composeui.")
        for base in renderer_type.__mro__
        if base not in TextualWidgetRenderer.__mro__
    )


@functools.cache
def _hears_its_parts(widget_type: type[Widget]) -> bool:
    """Tell whether a widget of Textual or ComposeUI can follow the messages of its own parts.

    A `RadioSet` learns from its buttons which one is on. What it posts then is blocked too: a
    message made in the handling of another one keeps what the other blocks.
    """
    return any(
        base.__module__.startswith("composeui.")
        or (base.__module__.startswith("textual.") and _own_messages(base))
        for base in widget_type.__mro__
        if base not in Widget.__mro__
    )


# Textual has no hook around a handler: this is the name that its module calls
_invoke = message_pump.invoke  # type: ignore[attr-defined]


async def _invoke_given_back(callback: Callable[..., object], *params: object) -> object:
    """Call a handler of a message, and go on after a change that the view refused.

    Textual stops a widget, and the app, at the first error of a handler. The message's next
    handlers still run: `Widget`'s own takes the focus off the field that the user leaves.
    """
    with contextlib.suppress(GivenBackError):
        return await _invoke(callback, *params)
    return None


message_pump.invoke = _invoke_given_back  # type: ignore[attr-defined]


#: whether `asyncio.Lock` binds the current event loop when built (Python 3.9), not when used
_LOCKS_BIND_WHEN_BUILT = sys.version_info < (3, 10)


def _ensure_event_loop() -> None:
    """Give the main thread an event loop when it has none, before Textual widgets are built.

    On Python 3.9, a widget's lock binds the current loop when it is built, and
    `asyncio.run` leaves the main thread without one. Textual's `App.run` then runs on the
    loop set here and leaves it open, as Python's own first loop of the main thread: no
    second loop is made. Another thread gets no loop: it would never run nor close.
    """
    is_main_thread = threading.current_thread() is threading.main_thread()
    if _LOCKS_BIND_WHEN_BUILT and is_main_thread:  # pragma: no cover (Python 3.9 only)
        try:
            asyncio.get_event_loop()
        except RuntimeError:
            asyncio.set_event_loop(asyncio.new_event_loop())


#: the class a row's field widget has while the row is invalid (`FormRowView.is_invalid`),
#: styled by the composeui widgets. Not Textual's own `-invalid`: `Input` resets that one
#: from its validators on every keystroke
ROW_INVALID_CLASS = "-row-invalid"
#: the least rows of a view that fills its column (`FILL`): a terminal has few rows to spare
FILLED_MIN_ROWS = 8
#: a terminal's row is about this tall: how many rows a height in pixels takes
PIXELS_PER_ROW = 16


class SharedKeysApp(App[None]):
    """An app whose actions can share a key: the one shown and enabled has it."""

    @abstractmethod
    def refresh_shared_keys(self) -> None:
        """Show which action has each shared key, once a view is enabled or disabled."""


class TextualWidgetRenderer(Renderer[TView, TWidget]):
    #: whether the widget is a form row's field, showing the row as invalid
    _marks_invalid: ClassVar[bool] = False
    #: whether it draws a part of a form row other than its field, such as its label: the
    #: row's `tooltip` is its field's
    _is_row_part: ClassVar[bool] = False

    def __init__(self, view: TView) -> None:
        _ensure_event_loop()
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_visible,
                "is_enabled": self._refresh_enabled,
            }
        )
        if not (self._is_row_part and isinstance(view, FormRowView)):
            self._refresh_dispatcher["tooltip"] = self._refresh_tooltip
        #: whether the view takes the spare height of its column (`FILL`): set by `fill`
        self.fills = False
        # a mixin of views that mypy can't see a view of the type variable take
        if isinstance(cast("object", view), EnlargeMixin):
            self._refresh_dispatcher.update(
                {
                    "can_enlarge": self._refresh_can_enlarge,
                    "enlarge_text": self._refresh_enlarge_text,
                    "restore_text": self._refresh_restore_text,
                }
            )
        if self._marks_invalid and isinstance(view, FormRowView):
            # only a row has these: the same renderer also draws a standalone field
            self._refresh_dispatcher.update(
                {
                    name: self._invalid_refresher(name)
                    for name in ("log_message", "log_type", "has_form_error")
                }
            )
        elif self._marks_invalid and isinstance(cast("object", view), _RefusingInput):
            # outside a form, a field has no message: it only shows as invalid
            self._refresh_dispatcher["_refused_text"] = self._refresh_refused_text

    def fill(self, minimum_height: int | None = None) -> None:
        """Take the spare height of the column holding the view (`FILL`), whatever its height.

        The view keeps at least `minimum_height` pixels, None for a few rows.
        A renderer whose view has a height of its own overrides it to give that up too.
        """
        self.fills = True
        widget = self._rendered_object
        assert widget is not None  # a column fills a view it added
        widget.styles.height = "1fr"
        widget.styles.min_height = (
            FILLED_MIN_ROWS
            if minimum_height is None
            else max(1, round(minimum_height / PIXELS_PER_ROW))
        )

    @property
    def widget(self) -> TWidget | None:
        return self._rendered_object

    @override
    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        _call_on_app_thread(self._get_app(), callback)

    def _get_app(self) -> App[Any] | None:
        if self._rendered_object is None:
            return None
        return _app_of(self._rendered_object)

    @override
    def refresh(self) -> None:
        # Textual widgets aren't thread-safe (see `App.call_from_thread`'s own
        # docstring) - state can legitimately change from a non-main thread (e.g.
        # `MainView.load_state` running as part of a worker-dispatched file-open
        # action, see `_ComposeUIApp.action_trigger`). `call_on_main_thread` already
        # falls back to a direct call when we're already on the right thread, so this
        # is a no-op in the common case.
        self.call_on_main_thread(self._refresh_if_mounted)

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        self.call_on_main_thread(
            functools.partial(self._refresh_attribute_if_mounted, attr_name, value)
        )

    def _is_waiting_to_mount(self) -> bool:
        """Tell whether the widget isn't mounted yet: the app not running, its screen not shown.

        Some widgets refuse their state until mounted: an `Input` its text, a `Select` its
        options, as its parts are built while it mounts. Whatever mounts them gives them
        their state then: the app's own mount, a list's new item, a form dialog's screen.
        """
        widget = self._rendered_object
        return widget is not None and not (widget.is_attached and widget.is_mounted)

    def _quieting(self) -> AbstractContextManager[None]:
        """Keep the widget from posting its own messages: they report the user's changes.

        In a widget of an app or a package, those of the widgets inside it too. ComposeUI's own
        quiet what they hold themselves: a page of a thousand widgets isn't walked at each change.
        """
        widget = self._rendered_object
        if widget is None:
            raise NoRenderedObjectError
        if _draws_our_widget(type(self)):
            return widget.prevent(*_own_messages(type(widget)))
        inner: set[type[Widget]] = set()
        pending: list[Widget] = [widget]
        while pending:
            shown = pending.pop()
            inner.add(type(shown))
            if not _hears_its_parts(type(shown)):
                pending.extend(shown.children)
        return widget.prevent(*itertools.chain.from_iterable(map(_own_messages, inner)))

    def _refresh_if_mounted(self) -> None:
        if not self._is_waiting_to_mount():
            for name in USE_FIELDS:  # heard, as in `_refresh_attribute_if_mounted`
                super().refresh_attribute(name, getattr(self._view, name))
            with self._quieting():
                super().refresh()

    def _refresh_attribute_if_mounted(self, attr_name: str, value: Any) -> None:
        if not self._is_waiting_to_mount():
            # the tabs hear from a pane that it is disabled
            is_value = attr_name not in USE_FIELDS
            with self._quieting() if is_value else contextlib.nullcontext():
                super().refresh_attribute(attr_name, value)
            app = self._get_app()
            if attr_name == "is_enabled" and isinstance(app, SharedKeysApp):
                app.refresh_shared_keys()  # an action's button can be in the widget

    @staticmethod
    def _refresh_visible(_view: TView, rendered_object: TWidget, value: bool) -> None:
        if not value:
            put_back_inside(rendered_object)  # Textual would keep drawing it, enlarged
        rendered_object.display = value

    def _refresh_can_enlarge(self, _view: TView, rendered_object: TWidget, value: bool) -> None:
        assert isinstance(rendered_object, Enlargeable)  # a view that can enlarge has one
        rendered_object.set_can_enlarge(shown=value, grow=self._grow)

    @staticmethod
    def _refresh_enlarge_text(_view: TView, rendered_object: TWidget, value: str) -> None:
        assert isinstance(rendered_object, Enlargeable)  # a view that can enlarge has one
        rendered_object.set_enlarge_text(value)

    @staticmethod
    def _refresh_restore_text(_view: TView, rendered_object: TWidget, value: str) -> None:
        assert isinstance(rendered_object, Enlargeable)  # a view that can enlarge has one
        rendered_object.set_restore_text(value)

    def _grow(self, *, grows: bool) -> None:
        """Give the widget all the rows it gets while enlarged (`grows`), then its own again.

        A renderer whose view has a height of its own overrides it.
        """

    @staticmethod
    def _refresh_enabled(_view: TView, rendered_object: TWidget, value: bool) -> None:
        rendered_object.disabled = not value

    @staticmethod
    def _refresh_tooltip(_view: TView, rendered_object: TWidget, value: str) -> None:
        # as text, not markup: a "[" in it shows as it is
        rendered_object.tooltip = Content(value) if value else None

    @staticmethod
    def _refresh_refused_text(_view: TView, rendered_object: TWidget, value: str) -> None:
        rendered_object.set_class(value != "", ROW_INVALID_CLASS)

    @staticmethod
    def _invalid_refresher(name: str) -> Callable[[TView, TWidget, Any], None]:
        """Mark the field once the row's attribute `name` changes to the given value."""

        def refresh(view: TView, rendered_object: TWidget, value: Any) -> None:
            is_invalid = isinstance(view, FormRowView) and view.is_invalid_once(name, value)
            rendered_object.set_class(is_invalid, ROW_INVALID_CLASS)

        return refresh


async def refresh_once_mounted(mounting: AwaitMount, view: View) -> None:
    """Give `view`'s widgets its state once mounted: Textual's widgets take it only then."""
    await mounting
    _refresh_tree(view)


def _refresh_tree(root: View) -> None:
    """Push each view's current state into its already-built (default) widget.

    Widgets are constructed bottom-up before the app runs (mirroring the Qt
    backend), but Textual reactives like `Input.value` need a running app to be
    *set* at all. So unlike Qt, the initial state can't be pushed in during that
    same construction pass. This walks the tree once the app has mounted, when it's
    finally safe to do so.
    """
    views: deque[View] = deque([root])
    while views:
        current = views.popleft()
        if isinstance(current.renderer, (Renderer, RendererContainer)):
            current.renderer.refresh()
        views.extend(current.children_views)
