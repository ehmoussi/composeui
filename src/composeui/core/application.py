"""The app: it builds the main view, wires its signals and runs it on a backend (`run`)."""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib
import importlib.util
import inspect
import logging
import logging.handlers
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Optional, Protocol, TextIO, TypeVar, cast
from urllib.parse import urlsplit

import attrs
from typing_extensions import Self, TypedDict, TypeVarTuple, Unpack, overload, override

from composeui.core._files import cleanup_abandoned
from composeui.core._views.base import _STREAM_HANDLER as VIEW_STREAM_HANDLER
from composeui.core._views.base import LOGGER as VIEW_LOGGER
from composeui.core._views.base import set_references
from composeui.core._views.tables import take_filter_patterns
from composeui.core.autosave import Autosave
from composeui.core.client import ClientCapabilities, set_client
from composeui.core.jobs import owned_by, starting_study
from composeui.core.reactivity import TRACE_LOGGER as REACTIVITY_LOGGER
from composeui.core.reactivity import start_reactions
from composeui.core.registry import RendererType, backend_names, find_backend, has_renderer
from composeui.core.reload import is_reloaded
from composeui.core.services import RunningServices
from composeui.core.signal import _STREAM_HANDLER as SIGNAL_STREAM_HANDLER
from composeui.core.signal import LOGGER as SIGNAL_LOGGER
from composeui.core.signal import Signal
from composeui.core.study import open_study
from composeui.core.webstyle import WebStyle
from composeui.core.webwidget import PageNeeds

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence

    from composeui.core.model import Model
    from composeui.core.qtstyle import QtStyle
    from composeui.core.services import Service
    from composeui.core.signal import (
        _BoundCallback,
        _MainViewCallback,
        _ModelCallback,
        _ViewMainCallback,
        _ViewMainModelCallback,
        _ViewModelCallback,
        _ViewOnlyCallback,
    )
    from composeui.core.theme import Theme
    from composeui.core.view import MainView, View

__all__ = [
    "Application",
    "ModelApplication",
    "WebSettings",
    "current_backend",
    "get_logger",
    "renders",
    "run",
]


LOGGER = logging.getLogger("COMPOSEUI")
_STREAM_HANDLER = logging.StreamHandler(sys.stdout)
_STREAM_HANDLER.setFormatter(logging.Formatter("%(asctime)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
LOGGER.addHandler(_STREAM_HANDLER)
_REACTIVITY_STREAM_HANDLER = logging.StreamHandler(sys.stdout)
_REACTIVITY_STREAM_HANDLER.setFormatter(_STREAM_HANDLER.formatter)
REACTIVITY_LOGGER.addHandler(_REACTIVITY_STREAM_HANDLER)
#: the size at which a log file starts again, its previous content kept beside it
_LOG_FILE_MAX_BYTES = 5 * 1024 * 1024
_LOG_OUTPUTS = (
    (LOGGER, _STREAM_HANDLER),
    (SIGNAL_LOGGER, SIGNAL_STREAM_HANDLER),
    (REACTIVITY_LOGGER, _REACTIVITY_STREAM_HANDLER),
    (VIEW_LOGGER, VIEW_STREAM_HANDLER),
)

# T = TypeVar("T", bound=MainView)
Ts = TypeVarTuple("Ts")

_ViewT_contra = TypeVar("_ViewT_contra", contravariant=True)
_MainViewT_contra = TypeVar("_MainViewT_contra", contravariant=True)
_ModelT_contra = TypeVar("_ModelT_contra", contravariant=True)
ViewT = TypeVar("ViewT", bound="View")
MainViewT = TypeVar("MainViewT", bound="MainView")
ModelT = TypeVar("ModelT", bound="Model")


_ViewTD = TypeVar("_ViewTD")
_MainViewTD = TypeVar("_MainViewTD")
_ModelTD = TypeVar("_ModelTD")
_TsD = TypeVarTuple("_TsD")


class AvailableBounds(TypedDict, Generic[_ViewT_contra, _MainViewT_contra]):
    """The arguments `Application.connect` can give a callback by name."""

    view: _ViewT_contra
    main_view: _MainViewT_contra


class AvailableModelBounds(TypedDict, Generic[_ViewT_contra, _MainViewT_contra, _ModelT_contra]):
    """The arguments `ModelApplication.connect` can give a callback by name."""

    view: _ViewT_contra
    main_view: _MainViewT_contra
    model: _ModelT_contra


class _ConnectDecorator(Protocol[_ViewTD, _MainViewTD, Unpack[_TsD]]):
    @overload
    def __call__(
        self, callback: Callable[[Unpack[_TsD]], None]
    ) -> Callable[[Unpack[_TsD]], None]: ...
    @overload
    def __call__(
        self, callback: _MainViewCallback[_MainViewTD, Unpack[_TsD]]
    ) -> _MainViewCallback[_MainViewTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewOnlyCallback[_ViewTD, Unpack[_TsD]]
    ) -> _ViewOnlyCallback[_ViewTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewMainCallback[_ViewTD, _MainViewTD, Unpack[_TsD]]
    ) -> _ViewMainCallback[_ViewTD, _MainViewTD, Unpack[_TsD]]: ...


class _ConnectModelDecorator(Protocol[_ViewTD, _MainViewTD, _ModelTD, Unpack[_TsD]]):
    @overload
    def __call__(
        self, callback: Callable[[Unpack[_TsD]], None]
    ) -> Callable[[Unpack[_TsD]], None]: ...
    @overload
    def __call__(
        self, callback: _MainViewCallback[_MainViewTD, Unpack[_TsD]]
    ) -> _MainViewCallback[_MainViewTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ModelCallback[_ModelTD, Unpack[_TsD]]
    ) -> _ModelCallback[_ModelTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _BoundCallback[_MainViewTD, _ModelTD, Unpack[_TsD]]
    ) -> _BoundCallback[_MainViewTD, _ModelTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewOnlyCallback[_ViewTD, Unpack[_TsD]]
    ) -> _ViewOnlyCallback[_ViewTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewMainCallback[_ViewTD, _MainViewTD, Unpack[_TsD]]
    ) -> _ViewMainCallback[_ViewTD, _MainViewTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewModelCallback[_ViewTD, _ModelTD, Unpack[_TsD]]
    ) -> _ViewModelCallback[_ViewTD, _ModelTD, Unpack[_TsD]]: ...
    @overload
    def __call__(
        self, callback: _ViewMainModelCallback[_ViewTD, _MainViewTD, _ModelTD, Unpack[_TsD]]
    ) -> _ViewMainModelCallback[_ViewTD, _MainViewTD, _ModelTD, Unpack[_TsD]]: ...


def _add_reference_to_signals(main_view: MainView, model: Model | None) -> None:
    set_references(main_view, main_view, model)
    if model is not None:
        main_view.jobs.set_model(model)
        for signal in model.signals:
            signal.set_main_view(main_view)
            signal.set_model(model)


class _Running:
    """The backend of the app this process runs, from the start of its build."""

    backend: ClassVar[RendererType | None] = None


def get_logger(name: str) -> logging.Logger:
    """Get a logger for app code, with ComposeUI's output and the level `--log` sets."""
    return LOGGER.getChild(name)


class _LogFile(logging.handlers.RotatingFileHandler):
    """The file of the log messages, which another app can write and rotate too."""

    _is_closed = False

    @override
    def emit(self, record: logging.LogRecord) -> None:
        if self._is_closed:  # from a thread already logging as the block ended
            _STREAM_HANDLER.emit(record)
        else:
            super().emit(record)

    @override
    def close(self) -> None:
        self.acquire()  # `handle` holds it while it emits
        try:
            self._is_closed = True
            super().close()
        finally:
            self.release()

    @override
    def doRollover(self) -> None:
        stream = self.stream
        assert stream is not None  # `shouldRollover` opened it
        if self._is_replaced(stream):  # posix only
            stream.close()
            self.stream = self._open()
            return
        try:
            super().doRollover()
        except OSError:  # Windows refuses to rename a file that another app has open
            self.stream = self._open()

    def _is_replaced(self, stream: TextIO) -> bool:
        """Say whether another app rotated the file, which this one would rotate away."""
        try:
            on_disk = Path(self.baseFilename).stat()
            return not os.path.samestat(os.fstat(stream.fileno()), on_disk)
        except FileNotFoundError:  # posix only
            return True


def check_writable(path: Path) -> None:
    """Raise an `OSError` if the file `path` can't be written; leave no new file behind."""
    is_new = not path.exists()
    with path.open("a", encoding="utf-8"):
        pass
    if is_new:
        path.unlink()


@contextlib.contextmanager
def logs_in_file(path: Path, *, names_file: bool = True) -> Iterator[None]:
    """Write ComposeUI's log messages to the file `path` instead of the standard output.

    The first message creates the file. After the block, the standard output shows its path,
    unless `names_file` is false.
    """
    log_file = _LogFile(
        path, maxBytes=_LOG_FILE_MAX_BYTES, backupCount=1, encoding="utf-8", delay=True
    )
    log_file.setFormatter(_STREAM_HANDLER.formatter)
    # each output is added before the other leaves: a job's thread can log at any time
    for logger, stream_handler in _LOG_OUTPUTS:
        logger.addHandler(log_file)
        logger.removeHandler(stream_handler)
    try:
        yield
    finally:
        for logger, stream_handler in _LOG_OUTPUTS:
            logger.addHandler(stream_handler)
            logger.removeHandler(log_file)
        is_written = log_file.stream is not None
        log_file.close()
        if is_written and names_file:
            LOGGER.info("Log messages written to %s", log_file.baseFilename)


def current_backend() -> RendererType | None:
    """Get the backend of the app running, e.g. `RendererType.QT`; None before an app is built.

    It is set before the app builds its main view, so the views can read it as they are
    built. To tell whether the backend shows a kind of view, use `renders` instead.
    """
    return _Running.backend


def renders(view_type: type[View]) -> bool:
    """Tell whether the backend of the app running shows views of `view_type`.

    For example, `MapView` shows on Qt and the web, but not on Textual, where an app can
    show a table of the points instead. False before an app is built.
    """
    backend = current_backend()
    keys = view_type._renderer_keys()  # noqa: SLF001 (the views' own rule)
    return backend is not None and len(keys) > 0 and all(has_renderer(backend, k) for k in keys)


class Application(Generic[MainViewT]):
    """An app showing the main view `build_main_view` builds; each backend has its own.

    The app builds its main view itself, so every backend takes the same arguments: a web
    app builds one per browser session.

    A test, which has no `run`, starts the app's `services` in a ``with`` block::

        with Application(build_main_view=AppView, services=[weather]) as app:
            ...

    Each app runs its own services. Once the app is built, a call to them waits for the block,
    also from a job that the main view starts as it is built. At its end, the services stop as
    they do when the app stops. Then the block raises one `ServiceError` that names each service
    whose setup still fails, or whose function failed after its ``yield``, as `running_services`
    does. A web
    test starts them with the test client instead, which logs these errors only.
    """

    #: the backend that shows the app, given by each backend's app (`current_backend`)
    backend: ClassVar[RendererType | None] = None
    #: whether the backend autosaves a main view with `MainView.autosave` (Qt, Textual)
    can_autosave: ClassVar[bool] = False
    #: whether the user sees the app's own main view (Qt, Textual), not a session's
    has_one_session: ClassVar[bool] = False

    def __init__(
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        services: Sequence[Service[Any]] = (),
    ) -> None:
        #: the work outside any session, which the app starts as it runs (`Service`)
        self.services = services
        # the app's own: its jobs' calls wait for their start
        self._running_services = RunningServices(services)
        cleanup_abandoned()  # what a crash left: nothing else would remove it
        take_filter_patterns()  # a mistyped setting stops the app here, not at a first filter
        if self.backend is not None:
            _Running.backend = self.backend
        set_client(self._client())
        with owned_by(self._running_services):  # a job started as it is built asks them
            self._main_view = build_main_view()
        self._args: argparse.Namespace | None = None
        self._parser = argparse.ArgumentParser()
        self._parser.add_argument("--debug", help="Run the app in debug mode", action="store_true")
        self._parser.add_argument(
            "-f", metavar="FILE", help="Open the app with the FILE study", type=Path
        )
        self._parser.add_argument("--log", help="Display the debug Log.", action="store_true")
        self._parser.add_argument(
            "--log-signals", help="Log all the emitted signals.", action="store_true"
        )
        self._parser.add_argument(
            "--log-reactivity",
            help="Log what schedules reactive methods and when they run.",
            action="store_true",
        )
        self._parser.add_argument(
            "--language", metavar="LANGUAGE", help="Show the app in LANGUAGE, e.g. fr."
        )
        self._add_reference_to_signals()
        # what the app does on its own as it starts isn't the user's change
        with starting_study(self._main_view.jobs):
            self._set_up()
            self._start_reactions()

    def _set_up(self) -> None:
        """Wire the main view once it's built: nothing here, `setup_model` with a model."""

    def _add_reference_to_signals(self) -> None:
        _add_reference_to_signals(self._main_view, None)

    @property
    def main_view(self) -> MainViewT:
        return self._main_view

    def connect(
        self, *, view: ViewT, signals: Sequence[Signal[Unpack[Ts]]]
    ) -> _ConnectDecorator[ViewT, MainViewT, Unpack[Ts]]:
        def wrapper(callback: Callable[..., None]) -> Callable[..., None]:
            available_bounds: AvailableBounds[ViewT, MainViewT] = {
                "view": view,
                "main_view": self._main_view,
            }
            requested_bounds = self._requested_kwargs(callback, tuple(available_bounds))
            bound = functools.partial(
                callback, **{k: v for k, v in available_bounds.items() if k in requested_bounds}
            )
            new_callback = cast("Callable[[Unpack[Ts]], None]", bound)
            for s in signals:
                s.connect(new_callback)
            return callback

        return cast("_ConnectDecorator[ViewT, MainViewT, Unpack[Ts]]", wrapper)

    def render(self, renderer_type: RendererType) -> None:
        self._main_view.is_visible = True
        self._main_view.render(renderer_type)

    def __enter__(self) -> Self:
        """Start the app's services, for a test: see the class."""
        self._running_services.start()
        return self

    def __exit__(self, _type: object, error: BaseException | None, _traceback: object) -> None:
        self._running_services.end_block(error)

    def run(self) -> None:
        self._args = self._parse_arguments()
        self._start()

    def _start(self) -> None:
        """Apply the command line and emit `loaded`, what comes before showing the main view."""
        assert self._args is not None
        if self._args.log or self._args.debug:
            LOGGER.setLevel(level=logging.DEBUG)
        else:
            LOGGER.setLevel(level=logging.INFO)
        if self._args.log_signals or self._args.debug:
            SIGNAL_LOGGER.setLevel(level=logging.DEBUG)
        else:
            SIGNAL_LOGGER.setLevel(level=logging.INFO)
        REACTIVITY_LOGGER.setLevel(
            logging.DEBUG if self._args.log_reactivity or self._args.debug else logging.INFO
        )
        if self._args.language is not None:
            self.main_view.set_language(self._args.language)
        # the file asked for wins: the work an unclean end left waits for the next start
        autosave = self._start_autosave(restores=self._args.f is None)
        with starting_study(self.main_view.jobs):
            if self._args.f is not None:
                open_study(self.main_view, self._study_model(), self._args.f)  # emits `loaded`
            else:
                self.main_view.loaded.emit()  # the study the app starts with is in place too
            self.main_view.apply_arguments(self._args)
        # what the user starts from: changes from now on are theirs
        self.main_view._mark_saved()  # noqa: SLF001
        # once the start's mark is taken; the backend asks about the work left once it shows
        # the main view (`Autosave.ask_restore`)
        self.main_view._autosave = autosave  # noqa: SLF001

    def _start_autosave(self, *, restores: bool) -> Autosave | None:
        """Take the main view's folder of autosaves, if it autosaves on this backend.

        Not under ``--reload``, which saves the study itself between two runs of the code.
        """
        assert self._args is not None
        if (
            not self.can_autosave
            or not type(self.main_view).autosave
            or getattr(self._args, "reload", False)
            or is_reloaded()
        ):
            return None
        return Autosave.start(self.main_view, self._study_model(), restores=restores)

    def _start_reactions(self) -> None:
        """Run the main view's reactive methods once it's wired (`setup_model`)."""
        start_reactions(self.main_view)

    def _client(self) -> ClientCapabilities:
        """Get what the app can do for its user (`MainView.client`): on their computer here."""
        return ClientCapabilities.local()

    def _study_model(self) -> Model | None:
        """Get the model opened, saved and started over with the views: none here."""
        return None

    def _parse_arguments(self) -> argparse.Namespace:
        # last: after the backend's own, which a subclass adds once built
        type(self.main_view).add_arguments(self._parser)
        args = self._parser.parse_args()
        if (
            args.f is not None
            and isinstance(args.f, Path)
            and args.f.is_file()
            and args.f.suffix != self.main_view.extension
        ):
            msg = (
                f"Invalid file extension: '{args.f.suffix}'. "
                f"Expected extension: '{self.main_view.extension}'. "
                "Please provide a file with the correct extension."
            )
            raise ValueError(msg)
        return args

    @staticmethod
    def _requested_kwargs(callback: object, names: tuple[str, ...]) -> frozenset[str]:
        try:
            params = inspect.signature(callback).parameters  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return frozenset()
        return frozenset(name for name in names if name in params)


class ModelApplication(Application[MainViewT], Generic[MainViewT, ModelT]):
    """An app with a model beside its main view, given to the callbacks asking for `model`.

    `setup_model` wires them once both are built, e.g. to refresh views when the model
    changes.
    """

    def __init__(
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        build_model: Callable[[], ModelT],
        setup_model: Callable[[MainViewT, ModelT], None] | None = None,
        services: Sequence[Service[Any]] = (),
    ) -> None:
        # first: the base class gives it to the signals
        self._model = build_model()
        self._wire_model = setup_model
        super().__init__(build_main_view=build_main_view, services=services)

    @override
    def _set_up(self) -> None:
        if self._wire_model is not None:
            self._wire_model(self._main_view, self._model)

    @override
    def _add_reference_to_signals(self) -> None:
        _add_reference_to_signals(self._main_view, self._model)

    @property
    def model(self) -> ModelT:
        return self._model

    @override
    def _study_model(self) -> ModelT:
        return self._model

    @override
    def connect(
        self, *, view: ViewT, signals: Sequence[Signal[Unpack[Ts]]]
    ) -> _ConnectModelDecorator[ViewT, MainViewT, ModelT, Unpack[Ts]]:
        def wrapper(callback: Callable[..., None]) -> Callable[..., None]:
            available_bounds: AvailableModelBounds[ViewT, MainViewT, ModelT] = {
                "view": view,
                "main_view": self._main_view,
                "model": self._model,
            }
            requested_bounds = self._requested_kwargs(callback, tuple(available_bounds))
            bound = functools.partial(
                callback, **{k: v for k, v in available_bounds.items() if k in requested_bounds}
            )
            new_callback = cast("Callable[[Unpack[Ts]], None]", bound)
            for s in signals:
                s.connect(new_callback)
            return callback

        return cast("_ConnectModelDecorator[ViewT, MainViewT, ModelT, Unpack[Ts]]", wrapper)


#: environment variable naming the backend `run` started: a process the app starts again,
#: e.g. the web's ``--reload`` server, gets the command line without ``--backend``
BACKEND_VARIABLE = "COMPOSEUI_BACKEND"


#: the name of an HTTP header: a token (RFC 9110)
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
#: environment variable that gives the web server more host names, separated by commas, to
#: those of `WebSettings.allowed_hosts`: a deployment's domain, set where the server runs
ALLOWED_HOSTS_VARIABLE = "COMPOSEUI_ALLOWED_HOSTS"
#: the host name of an address, as a browser sends it in ``Host`` (an ASCII name, no port);
#: ``*`` stands for every name
_HOST_NAME = re.compile(r"\*|[0-9A-Za-z_-]+(?:\.[0-9A-Za-z_-]+)*\.?")


def _check_host_names(names: Iterable[object], where: str) -> None:
    """Raise `ValueError` for a name of `names` that isn't the host name of an address."""
    for name in names:
        if not isinstance(name, str):
            msg = f"{where} has {name!r}, which isn't a host name's text"
            raise TypeError(msg)
        if _HOST_NAME.fullmatch(name) is None:
            msg = (
                f"{where} has {name!r}, which isn't a host name such as 'app.example.org':"
                " no scheme, port, path or wildcard, and a name of other letters in its ASCII"
                " form ('xn--...')"
            )
            raise ValueError(msg)


def take_allowed_hosts() -> tuple[str, ...]:
    """Get the host names of ``COMPOSEUI_ALLOWED_HOSTS``; a value nobody can read is an error."""
    setting = os.environ.get(ALLOWED_HOSTS_VARIABLE, "")
    names = tuple(name.strip() for name in setting.split(",") if name.strip() != "")
    # a security setting: a typo mustn't leave a name out, unnoticed until users get refused
    _check_host_names(names, ALLOWED_HOSTS_VARIABLE)
    return names


def _host_names(value: Iterable[str]) -> tuple[str, ...]:
    """Convert `WebSettings.allowed_hosts` to a tuple; refuse a lone name, a string of letters."""
    if isinstance(value, str):
        msg = f"allowed_hosts={value!r} must be a tuple of names, such as ({value!r},)"
        raise TypeError(msg)
    return tuple(value)


#: a number of bytes: None would limit nothing, on a server open to all
_BYTES = (attrs.validators.instance_of(int), attrs.validators.ge(0))


@attrs.frozen(kw_only=True)
class WebSettings:
    """The settings of a web server: its limits, client, host names and login proxy.

    Pass them to `run`, which gives them to the web backend only, e.g.
    ``run(build_main_view, web_settings=WebSettings(session_ttl=8 * 3600.0))``. A
    `WebApplication` takes them as ``settings``. "Serving the app to other users" in
    Deploying explains when to change them.
    """

    #: Seconds without a request before a session ends. Its browser then gets a new, empty
    #: session, and its user loses what they didn't save. Raise it when users leave the page
    #: open for long periods, such as a working day.
    session_ttl: float = 3600.0
    #: Seconds after a browser's last visit that it keeps its id (`MainView.browser_id`),
    #: in the session cookie, or `session_ttl` if longer, at most 400 days: a browser keeps
    #: no cookie longer. Each visit starts them again. Set it longer than `session_ttl`, so
    #: that a browser keeps its id once its session ends, e.g. a year. Without a
    #: `session_folder`, a restart of the server gives every browser a new id, except with
    #: ``--reload``.
    browser_ttl: float = 14 * 24 * 3600.0
    #: Most sessions in memory at once. Past it, a new browser gets an error (503) until a
    #: session ends, and the open sessions keep working. Each session holds its main view,
    #: and its model if the app has one. Sessions on disk don't count.
    max_sessions: int = 1000
    #: Whether each tab of a browser gets a session of its own, rather than every tab of
    #: the browser sharing one. The tab's address then names its session (``?tab=``), so
    #: that a reload keeps it. A new tab starts a new session, and so does a copy of the
    #: address while its tab is open. Set it when users open the app in several tabs to
    #: work on different things. Each tab then holds its main view in memory until its
    #: session ends, also once closed (see `session_ttl` and `session_idle`).
    session_per_tab: bool = False
    #: The pages whose widgets a session keeps in memory, the one shown included: the last ones
    #: shown of each router, at least 2. The session frees the widgets of the others, and makes
    #: them again as their page shows. The views stay, with what the app and the user set. None
    #: keeps every page: set it when the users go back and forth between many pages, and their
    #: pages take long to show.
    kept_pages: Optional[int] = attrs.field(default=3)
    #: Seconds without a request before a session is saved to disk and its memory freed.
    #: Its next request opens it again and reloads its page. None keeps every session in
    #: memory. Set it when dozens of sessions stay open but idle. A session that holds what
    #: a study doesn't keep stays in memory (see `MainView.can_hibernate`).
    session_idle: Optional[float] = None
    #: Most sessions on disk at once, with `session_idle` or `session_folder`. Past it, idle
    #: sessions stay in memory, and the server's stop saves no more.
    max_saved_sessions: int = 10_000
    #: The folder where the sessions outlive a restart of the server. The server saves
    #: every session there as it stops, and keeps there the key that signs the cookies and
    #: the files uploaded to path fields and table cells. With `session_idle`, the idle
    #: sessions wait there, and survive a crash too. A crash loses the sessions in memory.
    #: A session that holds what a study doesn't keep (see `MainView.can_hibernate`) is lost
    #: at a restart. One server at a time uses a folder, of its own. A ``--reload`` server
    #: keeps its own. None, the default, loses every session at a restart.
    session_folder: Optional[Path] = attrs.field(
        default=None, converter=attrs.converters.optional(Path)
    )
    #: The largest file, in bytes, that a user can upload, 5 MiB by default, or the files of one
    #: choice together; not a study (`max_study_size`). For example,
    #: ``max_upload_size=200 * 1024 * 1024``. A server of one user (``--local``, or a `client`
    #: whose `ClientCapabilities.multi_user` is False) takes files of any size, as Qt and
    #: Textual do.
    max_upload_size: int = attrs.field(
        default=5 * 1024 * 1024,
        validator=_BYTES,
    )
    #: The largest study file, in bytes, that Open takes, 5 MiB by default. The data of a `Model`
    #: may take 20 times that size once unpacked. Save still downloads a larger study, warns the
    #: user, and doesn't count it as saved. A server of one user takes a study of any size, as
    #: for `max_upload_size`.
    max_study_size: int = attrs.field(
        default=5 * 1024 * 1024,
        validator=_BYTES,
    )
    #: The bytes that an upload leaves free on the disk, 1 GiB by default: the server refuses a
    #: file that goes below it. 0 refuses only when the disk is full. Lower it for a small
    #: container: ``min_free_disk=100 * 1024 * 1024``.
    min_free_disk: int = attrs.field(
        default=1024 * 1024 * 1024,
        validator=_BYTES,
    )
    #: Most large downloads (`StreamContent`) sent at once, for all sessions. Each takes a
    #: thread until it is sent, and the next waits for one to end. Raise it when many users
    #: download large files at the same time.
    max_download_streams: int = 8
    #: Most large downloads sent at once for one session, so that one browser can't take
    #: them all. Its next download waits without taking a place of the server's.
    max_session_download_streams: int = 2
    #: Seconds that a server which stops, or restarts with ``--reload``, waits for the
    #: requests in progress, such as a large download, before it ends them. None waits for
    #: all of them.
    shutdown_timeout: Optional[int] = 5
    #: Whether table filters take regular expressions (``/pattern/``). Set it to False for a
    #: public app: a crafted expression can make every session wait for a long time.
    filter_patterns: bool = True
    #: What the app can do for its users (`MainView.client`). The default,
    #: `ClientCapabilities.served`, suits a server that users reach from their own
    #: computers. Set `ClientCapabilities.local` for a server on the user's own computer,
    #: outside a container: `MainView.open_folder` then opens their file manager,
    #: `display_path` shows the whole path, and uploads and Open take files of any size. The
    #: server then refuses to start with a ``--host`` that other computers reach, a
    #: `user_header`, or host names in `allowed_hosts`. The web backend's ``--local`` option
    #: sets it.
    client: ClientCapabilities = attrs.field(factory=ClientCapabilities.served)
    #: The header that names the user, which a login proxy in front of the server sets on
    #: each request, such as ``"Remote-User"`` or ``"X-Forwarded-User"`` (`MainView.user`,
    #: its `User.id`). The server then answers 403 to a request without it, and gives each
    #: user sessions of their own. Set it only when the proxy alone reaches the server, and
    #: always sets the header: a request that reaches the server another way can name any
    #: user. None, the default, reads no user.
    user_header: Optional[str] = attrs.field(default=None)
    #: The header that gives the user's name for display, such as ``"Remote-Name"``
    #: (`User.name`), with `user_header` only. A request without it, or with a name that
    #: isn't UTF-8, gives no name. The proxy must set it on each request too.
    user_name_header: Optional[str] = attrs.field(default=None)
    #: The header that gives the user's email address, such as ``"Remote-Email"`` or
    #: ``"X-Forwarded-Email"`` (`User.email`), as `user_name_header` gives the name.
    user_email_header: Optional[str] = attrs.field(default=None)
    #: The login proxy's address that logs the user out, such as ``"/oauth2/sign_out"``: a
    #: path of the server, or an ``http`` or ``https`` URL, with `user_header` only. The page
    #: then has a Log out entry, which calls `MainView.on_log_out`. None, the default, has no
    #: Log out.
    logout_url: Optional[str] = attrs.field(default=None)
    #: The host names, besides ``localhost`` and IP addresses, that the server answers to,
    #: such as ``("app.example.org",)``: the name in the address of the app that the users
    #: open, without its port. The server answers 400 to a request for another name, so
    #: that another site can't reach the app by pointing its own name at the server's address
    #: (DNS rebinding). Add the name that a reverse proxy or a network gives the app. The
    #: environment variable ``COMPOSEUI_ALLOWED_HOSTS`` adds more, separated by commas.
    #: ``"*"`` answers every name, which lets other sites reach the app.
    allowed_hosts: tuple[str, ...] = attrs.field(default=(), converter=_host_names)
    #: What the app lets the scripts of its page do beyond the page's security policy, such as
    #: ``PageNeeds(images_from=["https://tiles.example.org"])``: what its widgets with a script
    #: say that they need (`WebWidget.needs`). A widget whose needs aren't all here doesn't show,
    #: and the log gives what to write.
    page_needs: PageNeeds = attrs.field(factory=PageNeeds)

    @allowed_hosts.validator
    def _check_allowed_hosts(
        self, _attribute: attrs.Attribute[object], value: tuple[str, ...]
    ) -> None:
        _check_host_names(value, "allowed_hosts")

    @kept_pages.validator
    def _check_kept_pages(self, _attribute: attrs.Attribute[object], value: int | None) -> None:
        # the page shown, and the one left, which the browser still shows until its answer
        if value is not None and value < 2:  # noqa: PLR2004
            msg = f"kept_pages={value} is below 2: the page shown and the one left last"
            raise ValueError(msg)

    @logout_url.validator
    def _check_logout_url(self, _attribute: attrs.Attribute[object], value: str | None) -> None:
        if value is None:
            return
        if self.user_header is None:
            msg = f"logout_url={value!r} needs a user_header: without a login, no one logs out"
            raise ValueError(msg)
        url = urlsplit(value)
        # a browser reads "/\host" as "//host": another site
        is_path = not url.scheme and not url.netloc and value[:1] == "/" and value[1:2] != "\\"
        is_url = url.scheme in {"http", "https"} and bool(url.netloc)
        # the address goes in a header: a percent-encoded ASCII URL, no space or control
        if (
            not (is_path or is_url)
            or not value.isascii()
            or not value.isprintable()
            or " " in value
        ):
            msg = f"logout_url={value!r} isn't a path of the server nor an http or https URL"
            raise ValueError(msg)

    @user_header.validator
    @user_name_header.validator
    @user_email_header.validator
    def _check_user_header(self, attribute: attrs.Attribute[object], value: str | None) -> None:
        if value is None:
            return
        if _HEADER_NAME.fullmatch(value) is None:
            msg = f"{attribute.name}={value!r} isn't the name of a header"
            raise ValueError(msg)
        if attribute.name == "user_header":
            return
        if self.user_header is None:
            msg = f"{attribute.name}={value!r} needs a user_header: the user's id"
            raise ValueError(msg)
        # header names ignore case: one header would give two of the user's values
        others = {"user_header": self.user_header, "user_name_header": self.user_name_header}
        for other, name in others.items():
            if other != attribute.name and name is not None and name.lower() == value.lower():
                msg = f"{attribute.name}={value!r} is the header of {other} too"
                raise ValueError(msg)


def _backend_settings(
    backend: RendererType,
    web_settings: WebSettings | None,
    web_style: WebStyle | None,
    theme: Theme | None,
    qt_style: QtStyle | None,
) -> dict[str, object]:
    """Get what the backend's applications take of the options of `run`."""
    settings: dict[str, object] = {}
    if backend is not RendererType.WEB:
        if theme is not None:
            settings["theme"] = theme
        if backend is RendererType.QT and qt_style is not None:
            settings["style"] = qt_style
        return settings
    # the web's applications take settings and a style, which holds its theme
    if web_settings is not None:
        settings["settings"] = web_settings
    if theme is not None:
        web_style = attrs.evolve(web_style or WebStyle(), theme=theme)
    if web_style is not None:
        settings["style"] = web_style
    return settings


def _take_backend(parser: argparse.ArgumentParser, default: RendererType) -> RendererType:
    """Get the backend that the command line names, else the environment, else `default`.

    The rest of the command line stays in `sys.argv`, for the app.
    """
    parser.add_argument("--backend")
    args, rest = parser.parse_known_args()
    # the app parses the command line itself when it runs
    sys.argv = [sys.argv[0], *rest]
    named: str = os.environ.get(BACKEND_VARIABLE, "") if args.backend is None else args.backend
    if named == default.name.lower():  # maybe of a package that isn't installed
        return default
    backend = find_backend(named) if named else None
    if backend is None and args.backend is not None:
        choices = ", ".join(map(repr, backend_names(default)))
        parser.error(f"argument --backend: invalid choice: {named!r} (choose from {choices})")
    return default if backend is None else backend


@overload
def run(
    build_main_view: Callable[[], MainViewT],
    *,
    build_model: Callable[[], Model] | None = None,
    setup_model: None = None,
    default_backend: RendererType = RendererType.WEB,
    web_settings: WebSettings | None = None,
    web_style: WebStyle | None = None,
    theme: Theme | None = None,
    qt_style: QtStyle | None = None,
    services: Sequence[Service[Any]] = (),
) -> None: ...
@overload
def run(
    build_main_view: Callable[[], MainViewT],
    *,
    build_model: Callable[[], ModelT],
    setup_model: Callable[[MainViewT, ModelT], None],
    default_backend: RendererType = RendererType.WEB,
    web_settings: WebSettings | None = None,
    web_style: WebStyle | None = None,
    theme: Theme | None = None,
    qt_style: QtStyle | None = None,
    services: Sequence[Service[Any]] = (),
) -> None: ...
def run(  # noqa: PLR0913 (each is an option of the app)
    build_main_view: Callable[[], MainViewT],
    *,
    build_model: Callable[[], ModelT] | None = None,
    setup_model: Callable[[MainViewT, ModelT], None] | None = None,
    default_backend: RendererType = RendererType.WEB,
    web_settings: WebSettings | None = None,
    web_style: WebStyle | None = None,
    theme: Theme | None = None,
    qt_style: QtStyle | None = None,
    services: Sequence[Service[Any]] = (),
) -> None:
    """Run the app on the backend the command line names, e.g. ``--backend qt``.

    Without ``--backend``, on the one `BACKEND_VARIABLE` names, else on `default_backend`. The
    rest of the command line goes to the backend's app (``-f``, ``--language``, ``--port``,
    ``--help``...). Only that backend is imported, so the others' extras needn't be installed;
    without its own, it stops and names the extra. A package can add a backend of its own
    (`composeui.core.registry`). With `build_model`, the app has a model, wired to its main view
    by `setup_model`: once, or per session on the web. Each backend shows the app in the colors
    of `theme`, as far as it can. On the web, the server keeps to `web_settings`, and the pages
    take the look of `web_style`; the other backends ignore them, and so the theme of a
    `web_style`. If you pass `theme`, leave the theme in `web_style` at its default. On Qt, the
    app takes the stylesheets and fonts of `qt_style`; the other backends ignore it. The app
    starts `services` as it runs, and stops them as it ends: one of each, whatever the number of
    web sessions (`composeui.core.services`).
    """
    if build_model is None and setup_model is not None:
        msg = "setup_model needs a model: pass build_model too"
        raise ValueError(msg)
    if theme is not None and web_style is not None and not web_style.theme.is_default():
        msg = "the theme is given twice: pass it as theme only, for every backend"
        raise ValueError(msg)
    parser = argparse.ArgumentParser(add_help=False)
    renderer_type = _take_backend(parser, default_backend)
    name, backend = renderer_type.name.lower(), renderer_type.value
    # a process that the app starts again inherits its environment, and so the backend
    os.environ[BACKEND_VARIABLE] = name
    try:
        module = importlib.import_module(backend.applications)
    except ImportError:
        # only what isn't installed: another import error is a bug, shown as it is
        missing = [
            module for module in backend.packages if importlib.util.find_spec(module) is None
        ]
        if not missing:
            raise
        needs = f"the {name} backend needs {', '.join(missing)}"
        if backend.extra:
            needs += f', from the {backend.extra} extra: pip install "composeui[{backend.extra}]"'
        parser.error(needs)
    settings = _backend_settings(renderer_type, web_settings, web_style, theme, qt_style)
    if len(services) > 0:
        settings["services"] = services
    app: Application[MainViewT]
    if build_model is None:
        app = module.APPLICATION(build_main_view=build_main_view, **settings)
    else:
        app = module.MODEL_APPLICATION(
            build_main_view=build_main_view,
            build_model=build_model,
            setup_model=setup_model,
            **settings,
        )
    app.run()
