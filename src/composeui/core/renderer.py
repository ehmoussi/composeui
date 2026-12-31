"""The base classes of the renderers, which show a view with a widget of a toolkit."""

from __future__ import annotations

import contextlib
import logging
from abc import ABCMeta, abstractmethod
from contextvars import ContextVar
from types import MappingProxyType, MethodType
from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar

from typing_extensions import Protocol, override

from composeui.core.reactivity import batch

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping
    from contextlib import AbstractContextManager
    from pathlib import Path
    from typing import Optional

    from composeui.core.view import DownloadedFile

    #: for each field in order, the function of the renderer's method showing it, or None
    #: for a handler of the renderer's own
    _HandlerTable = tuple[tuple[str, Optional[Callable[..., None]]], ...]

__all__ = [
    "MainRenderer",
    "MissingRefreshAttributeFunctionError",
    "NoRenderedObjectError",
    "Renderer",
    "RendererContainer",
    "ViewLike",
]


class ViewLike(Protocol):
    """What a renderer needs of every view: whether it is visible and enabled, its tooltip."""

    is_visible: bool
    is_enabled: bool
    tooltip: str


LOGGER = logging.getLogger("COMPOSEUI")

#: what a renderer's own code raises for a text that it can't read, such as `int("x")`
_UNREAD_ERRORS = (ValueError, TypeError, ArithmeticError)


class GivenBackError(Exception):
    """The view refused a user's change, which the renderer logs and undoes on screen.

    It leaves `Renderer.stop_refresh`, so that no callback hears of the change. What called the
    widget's handler then drops it, and the app goes on.
    """


class _UserChange:
    """What the fields of a view answer to the user's change that its renderer gives them."""

    __slots__ = ("converted", "error", "field", "view")

    def __init__(self, view: object) -> None:
        self.view = view
        #: the error of the field that refused it, and the field's name
        self.error: Exception | None = None
        self.field = ""
        #: the fields that hold another value than the user's, as their converter changed it
        self.converted: tuple[str, ...] = ()


#: the user's change that this thread is giving to a view
_USER_CHANGE: ContextVar[_UserChange | None] = ContextVar("user_change", default=None)


def note_refusal(view: object, field: str, error: Exception) -> None:
    """Note that `field` of `view` refuses its new value with `error`, if it's the user's."""
    change = _USER_CHANGE.get()
    if change is not None and change.view is view:
        change.error, change.field = error, field


def note_converted(view: object, field: str) -> None:
    """Note that a converter changed the new value of `field`, if it's the user's."""
    change = _USER_CHANGE.get()
    if change is not None and change.view is view:
        change.converted = (*change.converted, field)


#: the fields that say whether the user can use a view, not what it holds: a widget may report what
#: changing them does, such as the end of an edit
USE_FIELDS = ("is_visible", "is_enabled")


TView = TypeVar("TView", bound=ViewLike)
TObject = TypeVar("TObject")


class NoRenderedObjectError(Exception):
    """A renderer used before `Renderer.render` built its widget."""

    def __init__(self) -> None:
        super().__init__(
            "Cannot access rendered object because nothing has been rendered yet. "
            "Call `render()` first."
        )


class MissingRefreshAttributeFunctionError(Exception):
    """A changed field of a view that its renderer has no handler for."""

    def __init__(self, renderer: Renderer[Any, Any], attr_name: str) -> None:
        view = type(renderer._view).__name__  # noqa: SLF001 (its renderer, of this module)
        super().__init__(
            f"{view}.{attr_name} can't change once the view is shown: {type(renderer).__name__}"
            " has no handler to show the change. If it holds a child view, change the child's"
            " fields, or show and hide it with is_visible, rather than set another view."
        )


#: the handler tables the renderers share, by their content
_NO_HANDLERS: Mapping[str, Any] = MappingProxyType({})
_HANDLER_TABLES: dict[_HandlerTable, dict[str, Callable[..., None] | None]] = {}


class _RendererMeta(ABCMeta):
    """Shares a renderer's handlers once its `__init__`, and its subclasses', registered them."""

    @override
    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        renderer = super().__call__(*args, **kwargs)
        renderer._share_handlers()  # noqa: SLF001 (a renderer of the same class)
        return renderer


class Renderer(Generic[TView, TObject], metaclass=_RendererMeta):
    """The base of a backend's renderers: one shows a view with a widget of its toolkit.

    `render` builds the widget. `refresh_attribute` shows a new value of a field of the view,
    with the handler of `_refresh_dispatcher` for that field. The renderer sets the view's
    fields from the widget's signals, inside `stop_refresh`, so the view doesn't show them
    back.
    """

    #: none until the renderer is built: no handler runs during `__init__`
    _shared_handlers: Mapping[str, Callable[..., None] | None] = _NO_HANDLERS
    _own_handlers: Mapping[str, Callable[..., None]] = _NO_HANDLERS
    #: what the text being typed leaves to show at the end of the edit: the fields whose value
    #: isn't that text, and the error if the view refused it
    _late_fields: tuple[str, ...] = ()
    _late_error: Exception | None = None

    def __init__(self, view: TView) -> None:
        self._view = view
        self._rendered_object: TObject | None = None
        self._refresh_dispatcher: dict[str, Callable[[TView, TObject, Any], None]] = {}
        self._is_updating_state = False

    def _share_handlers(self) -> None:
        """Move the handlers of `_refresh_dispatcher` to the shared table and `_own_handlers`."""
        # its handlers are mostly its own methods, the same for each renderer of its class: a
        # page has a renderer per widget, and a web session a page. It shares a table with
        # the renderers registering the same methods for the same fields; only the others,
        # e.g. a lambda, stay its own
        own: dict[str, Callable[..., None]] = {}
        key: list[tuple[str, Callable[..., None] | None]] = []
        for name, handler in self._refresh_dispatcher.items():
            if isinstance(handler, MethodType) and handler.__self__ is self:
                key.append((name, handler.__func__))
            else:
                key.append((name, None))
                own[name] = handler
        table = tuple(key)
        self._shared_handlers = _HANDLER_TABLES.setdefault(table, dict(table))
        if own:
            self._own_handlers = own
        # read-only: a handler registered after `__init__` would be lost. Not `del`, which
        # would cost each renderer the dict of attribute names it shares with its class's
        self._refresh_dispatcher = _NO_HANDLERS  # type: ignore[assignment]

    def _handler(self, attr_name: str) -> Callable[[TView, TObject, Any], None]:
        function = self._shared_handlers[attr_name]
        if function is None:
            return self._own_handlers[attr_name]
        return MethodType(function, self)

    def has_attr(self, attr_name: str) -> bool:
        """Check if the attribute has an associated refresh function."""
        return attr_name in self._shared_handlers

    def follow_use(self) -> None:
        """Follow a new `is_visible` or `is_enabled` of the view, which holds it now.

        For what reads the views again: `refresh_attribute` shows a value before the view
        holds it, and the main thread can read the view between the two.
        """

    def is_updating_state(self) -> bool:
        return self._is_updating_state

    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Invoke `callback` on the thread that owns the GUI event loop.

        Default: no real thread affinity to worry about outside a GUI toolkit, so
        just call it directly. Toolkit-bound renderers (e.g. Qt, whose widgets can
        only be touched from the thread that created them) must override this to
        marshal the call onto their main thread instead.
        """
        callback()

    def post_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Have `callback` run on the GUI's thread, in order, if possible without waiting for it.

        For a job's thread, which may hold a lock that the callback needs. Default: as
        `call_on_main_thread`. A renderer whose `call_on_main_thread` waits overrides it.
        """
        self.call_on_main_thread(callback)

    @abstractmethod
    def render(self) -> None:
        """Build the widget that shows the view."""

    def render_view(self) -> None:
        """Build the widget (`render`), and have it show the view."""
        self.render()

    def refresh(self) -> None:
        """Show every field of the view that has a handler in `_refresh_dispatcher`."""
        if self._rendered_object is None:
            raise NoRenderedObjectError
        for attr_name in self._shared_handlers:
            if not hasattr(self._view, attr_name):
                msg = f"{attr_name} is not an attribute of the view {type(self._view).__name__}"
                raise AttributeError(msg)
            refresh = self._handler(attr_name)
            value = getattr(self._view, attr_name)
            refresh(self._view, self._rendered_object, value)

    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        """Show `value`, the new value of the view's field `attr_name`.

        Raises `MissingRefreshAttributeFunctionError` when no handler shows the field.
        """
        if self._rendered_object is None:
            raise NoRenderedObjectError
        if hasattr(self._view, attr_name):
            if attr_name in self._shared_handlers:
                if attr_name in self._late_fields:  # over the text typed, which is then gone
                    self._forget_refusal()
                refresh = self._handler(attr_name)
                refresh(self._view, self._rendered_object, value)
            else:
                raise MissingRefreshAttributeFunctionError(self, attr_name)
        else:
            msg = f"{attr_name} is not an attribute of the view {type(self._view)}"
            raise AttributeError(msg)

    def _end_typed(self) -> None:
        view: Any = self._view
        view._end_typed()  # noqa: SLF001 (View's hook for this)

    def _log_refusal(self, error: Exception) -> None:
        view: Any = self._view
        # the error's text can hold the value, such as a password
        shown_error = None if view._hides_text else error  # noqa: SLF001 (what its view asks)
        LOGGER.error(
            "%s refused the user's change: its widget shows the view's value again",
            type(view).__name__,
            exc_info=shown_error,
        )

    def _show_again(self, fields: tuple[str, ...]) -> None:
        """Show the value that the view holds in each of `fields`."""
        for name in fields:
            if self.has_attr(name):
                self.refresh_attribute(name, getattr(self._view, name))

    @contextlib.contextmanager
    def _take_change(
        self,
        *,
        stops_refresh: bool = True,
        is_typed: bool = False,
        unread: tuple[type[Exception], ...] = _UNREAD_ERRORS,
    ) -> Generator[None]:
        """Give the view the user's change in this block, and undo it on screen if it's refused.

        `unread` holds the errors of the block's own code that refuse the change too. With
        `is_typed`, the text stays until `_end_text`: the user may be on the way to a good one.
        """
        change = _UserChange(self._view)
        # the reactive methods run after the block: the changes they make to this view
        # reach its widget, which the block keeps from being refreshed
        with batch():
            token = _USER_CHANGE.set(change)
            if stops_refresh:
                self._is_updating_state = True
            try:
                yield
                error = None
            except Exception as raised:
                if raised is not change.error and not isinstance(raised, unread):
                    raise
                error = raised
            finally:
                _USER_CHANGE.reset(token)
                if stops_refresh:
                    self._is_updating_state = False
                    # it can hide the message of a value refused before, which the block would keep
                    self._end_typed()
            fields = change.converted
            if error is not None:
                # not the other fields if it's known: a table has a million rows
                is_known = error is change.error
                fields = (*fields, change.field) if is_known else tuple(self._shared_handlers)
            self._late_error, self._late_fields = error, fields
            if not is_typed:
                self._end_text()
            if error is not None:
                raise GivenBackError from error

    def stop_refresh(self) -> AbstractContextManager[None]:
        """Set the view from its widget in this block, without the view showing it back.

        When the view refuses the change, the widget shows the view's value again, and the error,
        logged, ends the handler without stopping the app. It does so too for a `ValueError`, a
        `TypeError` or an `ArithmeticError` of the block, such as that of `int(text)`.
        """
        return self._take_change()

    def taking_text(self) -> AbstractContextManager[None]:
        """Set the view from the text being typed, as `stop_refresh`, but a refused text stays.

        So the user can type 25 where the view refuses 2. `finish_edit` ends the edit: the widget
        then shows the view's value.
        """
        return self._take_change(is_typed=True)

    def giving_back(self) -> AbstractContextManager[None]:
        """Set the view from its widget in this block, which also shows the view's new value.

        For the rest as `stop_refresh`, but only for a value that a field of the view refuses.
        """
        return self._take_change(stops_refresh=False, unread=())

    def _forget_refusal(self) -> None:
        """Forget the text that the view refused: its widget shows the view's value already."""
        self._late_fields, self._late_error = (), None

    def drop_text(self) -> None:
        """Show the view's value over a refused text, not logged: the study was replaced."""
        self._late_error = None
        self._end_text()

    def _end_text(self) -> bool:
        """Show what the text typed left to show, as the edit ends; tell if it was refused."""
        fields, error = self._late_fields, self._late_error
        if error is None and not fields:
            return False
        self._forget_refusal()
        if error is not None:
            self._log_refusal(error)
        self._show_again(fields)
        return error is not None


class MainRenderer(Renderer[TView, TObject]):
    """A root-window renderer: the app-level operations a `MainView` relies on.

    Lets `MainView` talk to whichever backend rendered it through `isinstance`
    checks against this class alone, without importing any backend package.
    """

    #: whether the app's window is drawn on the main thread, which long work there
    #: freezes (Qt, Textual): a view then runs it in a job. The web's requests have
    #: threads of their own
    draws_on_main_thread: ClassVar[bool] = True
    #: whether Save writes the study's file where it was opened or saved, on this machine
    #: (Qt, Textual). The web's Save is a download: the browser keeps the file
    saves_in_place: ClassVar[bool] = True

    @abstractmethod
    def close(self) -> None:
        """Close the application."""

    @abstractmethod
    def open_file(self) -> Path | None:
        """Ask the user for an existing file path, blocking until answered."""

    @abstractmethod
    def save_file(self) -> Path | None:
        """Ask the user for a file path to save to, blocking until answered."""

    @abstractmethod
    def download(self, file: DownloadedFile) -> None:
        """Give the user `file`, as `MainView.download` says; don't wait."""

    def open_url(self, url: str) -> bool:
        """Open `url` in the user's browser its own way, e.g. a new tab; False if it has none.

        Without one, `MainView.open_url` opens it on the desktop.
        """
        return False

    def log_out(self) -> None:
        """Send the user to the login proxy's logout address; nothing without a login."""


class RendererContainer(Generic[TView]):
    """The renderers of a view shown by several widgets, e.g. a form row's label and field."""

    def __init__(self, view: TView, renderers: Mapping[str, Renderer[TView, Any]]) -> None:
        self._view = view
        self._renderers = dict(renderers)

    def follow_use(self) -> None:
        for renderer in self._renderers.values():
            renderer.follow_use()

    def is_updating_state(self) -> bool:
        return any(r.is_updating_state() for r in self._renderers.values())

    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        """Invoke `callback` on the thread that owns the GUI event loop.

        Delegates to one of its renderers: they all share the same toolkit and thread.
        """
        next(iter(self._renderers.values())).call_on_main_thread(callback)

    def post_on_main_thread(  # pragma: no cover (a main view, which `Jobs` asks, has one renderer)
        self, callback: Callable[[], None]
    ) -> None:
        """Have `callback` run on the GUI's thread, as `Renderer.post_on_main_thread` says."""
        next(iter(self._renderers.values())).post_on_main_thread(callback)

    def get_renderer(self, name: str) -> Renderer[TView, Any]:
        return self._renderers[name]

    @property
    def renderers(self) -> list[Renderer[TView, Any]]:
        return list(self._renderers.values())

    def render_view(self) -> None:
        """Build the widgets of every renderer, and have them show the view."""
        for renderer in self._renderers.values():
            renderer.render_view()

    def drop_text(self) -> None:
        """Show the view's value over a refused text, as `Renderer.drop_text`."""
        for renderer in self._renderers.values():
            renderer.drop_text()

    def _end_text(self) -> bool:
        """End the text typed in the widgets of every renderer; tell if one was refused."""
        refused = [renderer._end_text() for renderer in self._renderers.values()]  # noqa: SLF001 (of this module)
        return any(refused)

    def refresh(self) -> None:
        """Show every field of the view that a renderer has a handler for."""
        for renderer in self._renderers.values():
            renderer.refresh()

    def has_attr(self, attr_name: str) -> bool:
        """Check if a renderer has a handler for the field `attr_name`."""
        return any(renderer.has_attr(attr_name) for renderer in self._renderers.values())

    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        """Show `value` with each renderer that has a handler for the field `attr_name`."""
        for renderer in self._renderers.values():
            if renderer.has_attr(attr_name):
                renderer.refresh_attribute(attr_name, value)
