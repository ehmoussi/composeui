"""The application classes of the Textual backend."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

from typing_extensions import override

from composeui.core.application import (
    Application,
    ModelApplication,
    check_writable,
    logs_in_file,
)
from composeui.core.client import ClientCapabilities
from composeui.core.registry import RendererType
from composeui.core.reload import (
    is_reloaded,
    load_reloaded_state,
    run_reloading,
    save_reloaded_state,
    start_following,
    take_changes,
)
from composeui.textualcore._renderers.navigation import TextualMainRenderer
from composeui.textualcore.theme import apply_theme

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from composeui.core.backend import RunningServices
    from composeui.core.model import Model
    from composeui.core.services import Service
    from composeui.core.theme import Theme
    from composeui.core.view import MainView


#: seconds between two looks, in a reloaded app, at whether files changed
_CHANGES_CHECK_INTERVAL = 0.2
#: where the log messages go from the app's start: on the terminal, the app would cover them,
#: or they'd cover it
_LOG_FILE = Path("composeui.log")

LOGGER = logging.getLogger("COMPOSEUI")

MainViewT = TypeVar("MainViewT", bound="MainView")
ModelT = TypeVar("ModelT", bound="Model")


def _log_file(text: str) -> Path:
    """Get the file a user names, refused at once rather than losing its messages."""
    path = Path(text)
    try:
        check_writable(path)
    except OSError as error:
        message = f"can't write to it: {error}"
        raise argparse.ArgumentTypeError(message) from error
    return path


def _add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--reload",
        help="Run the app again when a Python file under the current directory changes.",
        action="store_true",
    )
    parser.add_argument(
        "--log-file",
        metavar="FILE",
        help=f"Write the log messages to FILE while the app runs (default: {_LOG_FILE}).",
        type=_log_file,
        default=_LOG_FILE,
    )


class _Run(NamedTuple):
    """An app ready to start, its command line parsed."""

    args: argparse.Namespace | None
    start: Callable[[], None]
    main_view: MainView
    model: Model | None
    render: Callable[[RendererType], None]
    theme: Theme | None
    services: RunningServices


def _exec(run: _Run) -> None:
    """Start the app, then show the main view until it exits, or run it again on every change.

    A supervisor never shows it, and closes its model first: the child processes open their own.
    """
    args, start, main_view, model, _render, _theme, services = run
    assert args is not None
    is_supervisor = args.reload and not is_reloaded()
    log_file = args.log_file
    try:
        check_writable(log_file)
    except OSError as error:  # only the default: not worth refusing to run from such a folder
        LOGGER.warning("No log file for this run, choose one with --log-file: %s", error)
        log_file = Path(os.devnull)  # a failed open would print its error on the terminal
    autosave = None
    is_clean = False
    try:
        # a supervisor only starts: its line would flash before the app covers it
        with logs_in_file(log_file, names_file=not is_supervisor and log_file == args.log_file):
            start()
            autosave = main_view._autosave  # noqa: SLF001 (the app's start took it)
            if not is_supervisor:
                is_clean = _show(run)
    finally:
        services.cancel()  # they end while the app's own data is closed
        try:
            # first: a job still running may read the model's data
            main_view.jobs._close()  # noqa: SLF001 (the app's own end)
            if autosave is not None:
                # before the model: a snapshot being written reads its data
                autosave.close(clean=is_clean)
            if model is not None:
                model.close()
        finally:
            services.stop()
    if is_supervisor:
        run_reloading()


def _show(run: _Run) -> bool:
    """Show the main view until the app exits; tell whether it exited cleanly.

    Textual catches an error of a callback, exits the app and shows it, with a return code
    of 1: not a clean exit, the autosave's folder is kept.
    """
    _args, _start, main_view, model, render, theme, services = run
    if is_reloaded():
        load_reloaded_state(main_view, model)
    render(RendererType.TEXTUAL)
    renderer = main_view.renderer
    app = renderer.app if isinstance(renderer, TextualMainRenderer) else None
    assert app is not None
    if theme is not None:
        apply_theme(app, theme)
    if is_reloaded():
        # on a change, the app saves its state and exits, as only a new process imports the
        # changed code afresh: the supervisor runs it again, which opens the state
        def exit_on_changes() -> None:
            if take_changes() is not None:
                save_reloaded_state(main_view, model)
                app.exit()

        def follow_changes() -> None:
            # once mounted, before the user's keys: a supervisor replacing the app as it
            # starts runs a new process, which opens the study of the previous run
            if not start_following():
                app.exit()
                return
            app.set_interval(_CHANGES_CHECK_INTERVAL, exit_on_changes)

        app.mounted_callbacks.append(follow_changes)
    services.start()
    app.run()
    return app.return_code == 0


def _terminal_client() -> ClientCapabilities:
    """Get a terminal app's capabilities: local, but no desktop over SSH or ``textual-serve``.

    The user's shell runs on the app's computer, so its paths are theirs. Over SSH, or in a
    browser through ``textual-serve`` (which sets ``TEXTUAL_DRIVER`` to its web driver), the
    desktop of that computer isn't the user's.
    """
    is_remote = (
        "SSH_CONNECTION" in os.environ
        or "SSH_TTY" in os.environ
        or "web_driver" in os.environ.get("TEXTUAL_DRIVER", "")
    )
    return ClientCapabilities(
        shares_files=True, can_open_on_desktop=not is_remote, multi_user=False
    )


class TextualApplication(Application[MainViewT]):
    """The Textual app: it shows the main view in the terminal, in the colors of `theme`."""

    backend = RendererType.TEXTUAL
    can_autosave = True
    has_one_session = True

    def __init__(
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        theme: Theme | None = None,
        services: Sequence[Service[Any]] = (),
    ) -> None:
        super().__init__(build_main_view=build_main_view, services=services)
        #: the colors that the app shows its views in, if not its own
        self.theme = theme
        _add_arguments(self._parser)

    @override
    def run(self) -> None:
        self._args = self._parse_arguments()
        _exec(
            _Run(
                self._args,
                self._start,
                self.main_view,
                None,
                self.render,
                self.theme,
                self._running_services,
            )
        )

    @override
    def _client(self) -> ClientCapabilities:
        return _terminal_client()


class TextualModelApplication(ModelApplication[MainViewT, ModelT]):
    """The Textual app with a model, which it closes once the app exits."""

    backend = RendererType.TEXTUAL
    can_autosave = True
    has_one_session = True

    def __init__(
        self,
        *,
        build_main_view: Callable[[], MainViewT],
        build_model: Callable[[], ModelT],
        setup_model: Callable[[MainViewT, ModelT], None] | None = None,
        theme: Theme | None = None,
        services: Sequence[Service[Any]] = (),
    ) -> None:
        #: the colors that the app shows its views in, if not its own
        self.theme = theme
        super().__init__(
            build_main_view=build_main_view,
            build_model=build_model,
            setup_model=setup_model,
            services=services,
        )
        _add_arguments(self._parser)

    @override
    def run(self) -> None:
        self._args = self._parse_arguments()
        _exec(
            _Run(
                self._args,
                self._start,
                self.main_view,
                self.model,
                self.render,
                self.theme,
                self._running_services,
            )
        )

    @override
    def _client(self) -> ClientCapabilities:
        return _terminal_client()


#: the backend's applications, for `composeui.core.application.run`
APPLICATION = TextualApplication
MODEL_APPLICATION = TextualModelApplication
