"""Tests for `run`, starting an app on the backend the command line names."""

from __future__ import annotations

import io
import logging
import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import attrs
import pytest
from typing_extensions import override

from composeui.core.application import (
    _STREAM_HANDLER,
    BACKEND_VARIABLE,
    Application,
    ModelApplication,
    WebSettings,
    _LogFile,
    check_writable,
    current_backend,
    get_logger,
    logs_in_file,
    renders,
    run,
)
from composeui.core.jobs import starting_study
from composeui.core.model import Model
from composeui.core.qtstyle import QtStyle
from composeui.core.registry import RendererType
from composeui.core.sqlitemodel import (
    DatabaseModel,
    SqliteDatabase,
    SqliteTable,
    per_session,
    table,
)
from composeui.core.study import save_study
from composeui.core.theme import Palette, Theme
from composeui.core.view import (
    ButtonView,
    FileView,
    InputView,
    LabelRowInputView,
    MainView,
    MapView,
    define_view,
)
from composeui.core.webstyle import WebStyle
from tests.typechecking import REJECTED, check_rejected_lines

if TYPE_CHECKING:
    import argparse

    from composeui.core.jobs import Job


@define_view
class _CountMainView(MainView):
    app_title = "Count"
    extension = ".count"


@define_view
class _StartMainView(MainView):
    """An app with an option of its own: the count it starts from."""

    app_title = "Start"
    extension = ".start"

    start: int = 0
    #: the study's count when the option applied; -1 until then
    count_then: int = -1

    @override
    @classmethod
    def add_arguments(cls, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--start", type=int, default=1, help="Count from START.")

    @override
    def apply_arguments(self, args: argparse.Namespace) -> None:
        self.count_then = self.start
        self.start = args.start


@pytest.mark.parametrize(
    ("arguments", "default_backend", "backend", "rest"),
    [
        (
            ["--backend", "qt", "-f", "a.count"],
            RendererType.WEB,
            RendererType.QT,
            ["-f", "a.count"],
        ),
        (
            ["--language", "fr", "--backend=textual"],
            RendererType.WEB,
            RendererType.TEXTUAL,
            ["--language", "fr"],
        ),
        (["--port", "8001"], RendererType.WEB, RendererType.WEB, ["--port", "8001"]),
        ([], RendererType.TEXTUAL, RendererType.TEXTUAL, []),
    ],
)
def test_run_starts_the_backend_the_command_line_names(
    arguments: list[str],
    default_backend: RendererType,
    backend: RendererType,
    rest: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[tuple[Application[_CountMainView], list[str]]] = []

    def record(app: Application[_CountMainView]) -> None:
        # what the app would parse
        started.append((app, sys.argv[1:]))

    applications = {
        renderer_type: pytest.importorskip(renderer_type.value.applications).MODEL_APPLICATION
        for renderer_type in RendererType
    }
    for application in applications.values():
        monkeypatch.setattr(application, "run", record)
    monkeypatch.setattr("sys.argv", ["count", *arguments])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)

    run(_CountMainView, build_model=Model, default_backend=default_backend)

    ((app, app_arguments),) = started
    assert type(app) is applications[backend]
    assert app_arguments == rest
    # for a process the app starts again, e.g. the web's `--reload` server
    assert os.environ[BACKEND_VARIABLE] == backend.name.lower()


@pytest.mark.parametrize("has_model", [False, True])
@pytest.mark.parametrize("backend", list(RendererType))
def test_run_gives_the_web_settings_and_style_to_the_web_backend_only(
    backend: RendererType, monkeypatch: pytest.MonkeyPatch, *, has_model: bool
) -> None:
    # Any: only the web's app has the `settings` that the test reads
    started: list[Any] = []
    module = pytest.importorskip(backend.value.applications)
    application = module.MODEL_APPLICATION if has_model else module.APPLICATION

    def record(app: Any) -> None:
        started.append(app)

    monkeypatch.setattr(application, "run", record)
    monkeypatch.setattr("sys.argv", ["count", "--backend", backend.name.lower()])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)
    settings = WebSettings(session_ttl=60.0)
    style = WebStyle(theme=Theme(radius_box="0"))

    run(
        _CountMainView,
        build_model=Model if has_model else None,
        web_settings=settings,
        web_style=style,
    )

    # Qt and Textual take no settings nor style: passing them would fail to build the app
    (app,) = started
    assert type(app) is application
    if backend is RendererType.WEB:
        assert app.settings is settings
        assert app.style is style


@pytest.mark.parametrize("has_model", [False, True])
@pytest.mark.parametrize("backend", list(RendererType))
def test_run_gives_the_theme_to_every_backend(
    backend: RendererType, monkeypatch: pytest.MonkeyPatch, *, has_model: bool
) -> None:
    # Any: the web's app holds the theme in its style, the others as their own
    started: list[Any] = []
    module = pytest.importorskip(backend.value.applications)
    application = module.MODEL_APPLICATION if has_model else module.APPLICATION

    def record(app: Any) -> None:
        started.append(app)

    monkeypatch.setattr(application, "run", record)
    monkeypatch.setattr("sys.argv", ["count", "--backend", backend.name.lower()])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)
    theme = Theme(light=Palette(primary="#1d4ed8"))
    # the web's stylesheets stay when a shared theme replaces its default
    style = WebStyle(theme=Theme(), folder=Path(), stylesheets=["app.css"])

    run(
        _CountMainView,
        build_model=Model if has_model else None,
        web_style=style,
        theme=theme,
    )

    (app,) = started
    if backend is RendererType.WEB:
        assert app.style.theme is theme
        assert app.style.stylesheets == ("app.css",)
    else:
        assert app.theme is theme


@pytest.mark.parametrize("has_model", [False, True])
@pytest.mark.parametrize("backend", list(RendererType))
def test_run_gives_the_qt_style_to_the_qt_backend_only(
    backend: RendererType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, has_model: bool
) -> None:
    # Any: only the Qt app has the `style` that the test reads
    started: list[Any] = []
    module = pytest.importorskip(backend.value.applications)
    application = module.MODEL_APPLICATION if has_model else module.APPLICATION

    def record(app: Any) -> None:
        started.append(app)

    monkeypatch.setattr(application, "run", record)
    monkeypatch.setattr("sys.argv", ["count", "--backend", backend.name.lower()])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)
    (tmp_path / "app.qss").write_text("QLabel { color: red; }")
    style = QtStyle(folder=tmp_path, stylesheets=["app.qss"])

    run(_CountMainView, build_model=Model if has_model else None, qt_style=style)

    # Textual and the web take no Qt style: passing it would fail to build the app
    (app,) = started
    assert type(app) is application
    if backend is RendererType.QT:
        assert app.style is style


def test_a_qt_app_s_stylesheet_that_qt_could_not_load_stops_it_before_its_model(
    tmp_path: Path,
) -> None:
    module = pytest.importorskip(RendererType.QT.value.applications)
    built: list[Model] = []

    def build_model() -> Model:
        built.append(Model())
        return built[-1]

    (tmp_path / "app.qss").write_text('@import "other.qss";')

    with pytest.raises(ValueError, match="@import is refused"):
        module.MODEL_APPLICATION(
            build_main_view=_CountMainView,
            build_model=build_model,
            style=QtStyle(folder=tmp_path, stylesheets=["app.qss"]),
        )
    assert built == []  # no model left open


def test_run_refuses_a_theme_given_twice() -> None:
    with pytest.raises(ValueError, match="the theme is given twice"):
        run(
            _CountMainView,
            web_style=WebStyle(theme=Theme(radius_box="0")),
            theme=Theme(radius_box="0"),
        )


@pytest.mark.parametrize("kind", ["APPLICATION", "MODEL_APPLICATION"])
@pytest.mark.parametrize("backend", list(RendererType))
def test_the_views_an_app_builds_see_its_backend_and_the_views_it_shows(
    backend: RendererType, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    application = getattr(pytest.importorskip(backend.value.applications), kind)
    monkeypatch.setattr("composeui.core.application._Running.backend", None)
    seen: list[tuple[RendererType | None, bool, bool, bool]] = []

    def build_main_view() -> MainView:
        # as a main view's own fields are built
        seen.append(
            (current_backend(), renders(MapView), renders(LabelRowInputView), renders(FileView))
        )
        return MainView()

    if kind == "APPLICATION":
        application(build_main_view=build_main_view)
    else:
        application(build_main_view=build_main_view, build_model=Model)

    # a map on Qt and the web only; a form row everywhere; a file dialog's view nowhere
    assert seen == [(backend, backend is not RendererType.TEXTUAL, True, False)]


def test_before_an_app_is_built_there_is_no_backend_and_no_view_shows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("composeui.core.application._Running.backend", None)

    assert current_backend() is None
    assert not renders(LabelRowInputView)


@pytest.mark.parametrize(
    ("arguments", "variable", "backend"),
    [
        # a process started again: the command line lost `--backend`
        (["--reload"], "web", RendererType.WEB),
        (["--backend", "textual"], "web", RendererType.TEXTUAL),  # the command line wins
        ([], "neither", RendererType.QT),  # not a backend: the default
    ],
)
def test_run_without_backend_starts_the_one_its_environment_names(
    arguments: list[str],
    variable: str,
    backend: RendererType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[Application[_CountMainView]] = []

    def record(app: Application[_CountMainView]) -> None:
        started.append(app)

    applications = {
        renderer_type: pytest.importorskip(renderer_type.value.applications).APPLICATION
        for renderer_type in RendererType
    }
    for application in applications.values():
        monkeypatch.setattr(application, "run", record)
    monkeypatch.setattr("sys.argv", ["count", *arguments])
    monkeypatch.setenv(BACKEND_VARIABLE, variable)

    run(_CountMainView, default_backend=RendererType.QT)

    (app,) = started
    assert type(app) is applications[backend]


def test_run_without_its_backend_s_extra_names_the_extra(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    applications = pytest.importorskip(RendererType.WEB.value.applications).__name__
    # imported again, as in an environment without the extra
    monkeypatch.delitem(sys.modules, applications)
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    monkeypatch.setattr("sys.argv", ["count", "--backend", "web"])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)

    with pytest.raises(SystemExit) as stopped:
        run(_CountMainView)

    assert stopped.value.code == 2
    assert 'needs uvicorn, from the web extra: pip install "composeui[web]"' in (
        capsys.readouterr().err
    )


def test_run_shows_an_import_error_of_a_backend_whose_extra_is_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    applications = pytest.importorskip(RendererType.WEB.value.applications).__name__
    monkeypatch.delitem(sys.modules, applications)
    # e.g. a bug in the backend's own code
    monkeypatch.setitem(sys.modules, "composeui.webcore.session", None)
    monkeypatch.setattr("sys.argv", ["count", "--backend", "web"])
    monkeypatch.delenv(BACKEND_VARIABLE, raising=False)

    with pytest.raises(ImportError, match=r"composeui\.webcore\.session"):
        run(_CountMainView)


def test_an_app_s_own_options_apply_once_its_study_is_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    study = _StartMainView(start=7)
    state_file = tmp_path / "a.start"
    study.save_state(state_file)
    monkeypatch.setattr("sys.argv", ["start", "-f", str(state_file), "--start", "3"])
    app = Application(build_main_view=_StartMainView)

    app.run()

    assert (app.main_view.count_then, app.main_view.start) == (7, 3)


@pytest.mark.parametrize("with_study", [False, True])
def test_an_app_emits_loaded_once_as_it_starts_with_or_without_a_study(
    with_study: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    argv = ["start"]
    if with_study:
        state_file = tmp_path / "a.start"
        _StartMainView(start=7).save_state(state_file)
        argv += ["-f", str(state_file)]
    monkeypatch.setattr("sys.argv", argv)
    app = Application(build_main_view=_StartMainView)
    starts: list[int] = []
    app.main_view.loaded.connect(lambda: starts.append(app.main_view.start))

    app.run()

    assert starts == [7 if with_study else 0]  # once, with the study in place


@pytest.mark.parametrize("with_study", [False, True])
def test_an_app_starts_without_unsaved_changes_once_its_options_apply(
    with_study: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    argv = ["start", "--start", "3"]
    if with_study:
        state_file = tmp_path / "a.start"
        _StartMainView(start=7).save_state(state_file)
        argv += ["-f", str(state_file)]
    monkeypatch.setattr("sys.argv", argv)
    app = Application(build_main_view=_StartMainView)

    app.run()

    assert not app.main_view.has_unsaved_changes()
    app.main_view.start = 4
    assert app.main_view.has_unsaved_changes()


@define_view
class _NoteMainView(MainView):
    extension = ".note"

    note: InputView = attrs.Factory(InputView)
    summary: InputView = attrs.Factory(InputView)


def _read(job: Job[str], text: str) -> str:
    """Read `text`, as a job reading what the next start reads again, e.g. a file."""
    del job
    return text


def _read_note(main_view: _NoteMainView, *, chained: bool = False) -> None:
    """Start a job that shows the note it reads; `chained`, a second one shows a summary."""
    job = main_view.jobs.start(_read, "from the job")

    def show(text: str) -> None:
        main_view.note.text = text
        if chained:  # the second job, started by the first one's callback
            summary = main_view.jobs.start(_read, "summary")
            summary.finished.connect(lambda text: setattr(main_view.summary, "text", text))

    job.finished.connect(show)


@pytest.mark.parametrize("where", ["setup_model", "loaded", "chained", "new"])
def test_what_the_app_s_own_jobs_give_as_the_study_starts_is_no_unsaved_change(
    where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["note"])

    def setup_model(main_view: _NoteMainView, _model: Model) -> None:
        if where == "setup_model":
            _read_note(main_view)
        else:
            main_view.loaded.connect(lambda: _read_note(main_view, chained=where == "chained"))

    app = ModelApplication(
        build_main_view=_NoteMainView, build_model=Model, setup_model=setup_model
    )
    app.run()
    main_view = app.main_view
    if where == "new":
        main_view.jobs.wait()
        main_view.file_menu.new.triggered.emit()  # without changes: no question
        assert main_view.note.text == ""
    main_view.jobs.wait()

    assert main_view.note.text == "from the job"
    assert main_view.summary.text == ("summary" if where == "chained" else "")
    assert not main_view.has_unsaved_changes()


class _ImportedNotes(SqliteTable):
    create = "CREATE TABLE notes (text TEXT NOT NULL)"


class _ImportedNotesDatabase(SqliteDatabase):
    notes = table(_ImportedNotes)


class _ImportedNotesModel(DatabaseModel):
    study = per_session(_ImportedNotesDatabase)

    def add(self, text: str) -> None:
        with self.study.connection(changing=self.study.notes) as db:
            db.execute("INSERT INTO notes VALUES (?)", (text,))


def _import_note(job: Job[None], model: _ImportedNotesModel) -> None:
    """Write a note into the model in the job's thread, as an import the next start makes."""
    del job
    model.add("imported")


def test_what_the_app_s_start_jobs_write_into_the_model_is_no_unsaved_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["note"])

    def setup_model(main_view: _NoteMainView, model: _ImportedNotesModel) -> None:
        def start_import() -> None:
            main_view.jobs.start(_import_note, model)

        main_view.loaded.connect(start_import)

    app = ModelApplication(
        build_main_view=_NoteMainView, build_model=_ImportedNotesModel, setup_model=setup_model
    )
    try:
        app.run()
        app.main_view.jobs.wait()
        assert not app.main_view.has_unsaved_changes()

        app.model.add("the user's")
        assert app.main_view.has_unsaved_changes()
    finally:
        app.model.close()


def test_a_job_started_while_another_thread_starts_the_study_is_the_user_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["note"])
    app = Application(build_main_view=_NoteMainView)
    app.run()
    main_view = app.main_view
    inside, done = threading.Event(), threading.Event()

    def open_on_a_worker() -> None:  # as Textual's Open does
        with starting_study(main_view.jobs):
            inside.set()
            assert done.wait(10)

    worker = threading.Thread(target=open_on_a_worker)
    worker.start()
    try:
        assert inside.wait(10)
        _read_note(main_view)  # on the main thread, e.g. from a timer
    finally:
        done.set()
        worker.join()
    main_view.jobs.wait()

    assert main_view.has_unsaved_changes()


@pytest.mark.parametrize("when", ["the user changed the study first", "the user started it"])
def test_what_a_job_gives_is_a_change_unless_it_reaches_the_study_as_it_started(
    when: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.argv", ["note"])
    app = Application(build_main_view=_NoteMainView)
    main_view = app.main_view
    if when == "the user changed the study first":
        main_view.loaded.connect(lambda: _read_note(main_view))
        app.run()
        main_view.summary.text = "the user's"  # before the job's result
    else:
        app.run()
        _read_note(main_view)  # e.g. from a button's click
    main_view.jobs.wait()

    assert main_view.note.text == "from the job"
    assert main_view.has_unsaved_changes()


def test_an_app_s_own_options_are_in_its_help(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["start", "--help"])
    with pytest.raises(SystemExit):
        Application(build_main_view=_StartMainView).run()
    help_text = capsys.readouterr().out
    assert "[--start START]" in help_text
    assert "Count from START." in help_text


def test_run_refuses_to_set_up_a_model_it_isn_t_given() -> None:
    with pytest.raises(ValueError, match="build_model"):
        # as an app whose code isn't type-checked calls it: a type check refuses the call
        run(_CountMainView, setup_model=lambda _main_view, _model: None)  # type: ignore[call-overload]  # ty: ignore[invalid-argument-type]


_RUN_CALLS = f"""\
from __future__ import annotations

from composeui.core.application import run
from composeui.core.model import Model
from composeui.core.view import MainView


class Study(Model):
    pass


def set_up(main_view: MainView, model: Study) -> None: ...


def set_up_numbers(main_view: MainView, model: int) -> None: ...


def start() -> None:
    run(MainView)
    run(MainView, build_model=Study)
    run(MainView, build_model=None, setup_model=None)
    run(MainView, build_model=Study, setup_model=set_up)
    run(MainView, setup_model=set_up)  {REJECTED}
    run(MainView, build_model=None, setup_model=set_up)  {REJECTED}
    run(MainView, build_model=Study, setup_model=set_up_numbers)  {REJECTED}
"""


def test_a_type_check_refuses_run_s_model_setup_without_its_model(tmp_path: Path) -> None:
    check_rejected_lines(tmp_path, _RUN_CALLS)


@pytest.mark.parametrize(
    ("options", "app_level", "signal_level", "reactivity_level"),
    [
        ([], logging.INFO, logging.INFO, logging.INFO),
        (["--log"], logging.DEBUG, logging.INFO, logging.INFO),
        (["--log-signals"], logging.INFO, logging.DEBUG, logging.INFO),
        (["--log-reactivity"], logging.INFO, logging.INFO, logging.DEBUG),
        (["--log-signals", "--log-reactivity"], logging.INFO, logging.DEBUG, logging.DEBUG),
        (["--debug"], logging.DEBUG, logging.DEBUG, logging.DEBUG),
    ],
)
def test_the_log_options_enable_debug_messages_for_the_requested_loggers(
    options: list[str],
    app_level: int,
    signal_level: int,
    reactivity_level: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loggers = [
        logging.getLogger(name)
        for name in ("COMPOSEUI", "COMPOSEUI_SIGNAL", "COMPOSEUI_REACTIVITY")
    ]
    for logger in loggers:
        monkeypatch.setattr(logger, "level", logger.level)  # for the other tests
    monkeypatch.setattr("sys.argv", ["count", *options])

    Application(build_main_view=_CountMainView).run()

    assert [logger.level for logger in loggers] == [app_level, signal_level, reactivity_level]


@pytest.mark.parametrize(("options", "is_shown"), [(["--log"], True), ([], False)])
def test_an_app_s_logger_shows_its_debug_messages_with_the_log_option(
    options: list[str],
    is_shown: bool,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    logger = logging.getLogger("COMPOSEUI")
    monkeypatch.setattr(logger, "level", logger.level)  # for the other tests
    monkeypatch.setattr("sys.argv", ["count", *options])
    Application(build_main_view=_CountMainView).run()

    get_logger("count").debug("The count is ready")

    assert ("The count is ready" in caplog.text) is is_shown


_LOGGING_TEXTUAL_APP = textwrap.dedent(
    """
    from composeui.core.application import get_logger
    from composeui.core.view import MainView, define_view
    from composeui.textualcore.textualapplication import TextualApplication

    LOGGER = get_logger("count")

    @define_view
    class CountMainView(MainView):
        app_title = "Count"

    def build_main_view():
        main_view = CountMainView()
        main_view.loaded.connect(lambda: LOGGER.info("at loaded"))
        return main_view

    class LoggingApplication(TextualApplication):
        def render(self, renderer_type):
            LOGGER.info("before the app")
            super().render(renderer_type)
            app = self.main_view.renderer.app
            def log_and_exit():
                LOGGER.info("while shown")
                app.exit()
            app.mounted_callbacks.append(log_and_exit)

    LoggingApplication(build_main_view=build_main_view).run()
    LOGGER.info("after the app")
    """
)


def _run_logging_textual_app(
    cwd: Path, *options: str, check: bool = True, script: str | None = None
) -> subprocess.CompletedProcess[str]:
    program = ["-c", _LOGGING_TEXTUAL_APP] if script is None else [script]
    return subprocess.run(  # noqa: S603 (a command the code builds, no user input)
        [sys.executable, *program, *options],
        cwd=cwd,
        env={
            **os.environ,
            # no terminal here
            "TEXTUAL_DRIVER": "textual.drivers.headless_driver:HeadlessDriver",
        },
        capture_output=True,
        text=True,
        timeout=60,
        check=check,
    )


@pytest.mark.parametrize(
    ("options", "name"),
    [([], "composeui.log"), (["--log-file", "other.log"], "other.log")],
)
def test_a_textual_app_writes_its_log_to_a_file_from_its_start_until_it_exits(
    options: list[str], name: str, tmp_path: Path
) -> None:
    pytest.importorskip("textual")

    result = _run_logging_textual_app(tmp_path, *options)

    log = (tmp_path / name).read_text(encoding="utf-8")
    assert "while shown" in log
    assert "at loaded" in log
    assert "before the app" in log
    assert "after the app" not in log
    assert "at loaded" not in result.stdout
    assert "before the app" not in result.stdout
    assert "while shown" not in result.stdout
    assert "after the app" in result.stdout
    assert f"Log messages written to {tmp_path / name}" in result.stdout


def test_a_log_file_is_created_and_named_only_after_a_first_message(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "app.log"

    with caplog.at_level(logging.INFO, logger="COMPOSEUI"), logs_in_file(path):
        pass

    assert not path.exists()
    assert "Log messages written" not in caplog.text


def test_a_log_file_keeps_only_its_previous_content_when_it_grows(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    logger = get_logger("count")

    with logs_in_file(path):
        for letter in "abc":
            logger.warning(letter * 6_000_000)

    assert "c" * 100 in path.read_text(encoding="utf-8")
    assert "b" * 100 in (tmp_path / "app.log.1").read_text(encoding="utf-8")
    assert not (tmp_path / "app.log.2").exists()


@pytest.mark.parametrize(
    "name", ["COMPOSEUI", "COMPOSEUI_SIGNAL", "COMPOSEUI_REACTIVITY", "COMPOSEUI_VIEW"]
)
def test_each_composeui_log_goes_to_the_file_until_the_code_raises(
    name: str, tmp_path: Path
) -> None:
    logger = logging.getLogger(name)
    path = tmp_path / "app.log"

    def log_and_stop() -> None:
        with logs_in_file(path):
            logger.warning("inside the block")
            raise ValueError("stop")  # noqa: EM101 (the test's own error)

    with pytest.raises(ValueError, match="stop"):
        log_and_stop()
    logger.warning("after the block")

    log = path.read_text(encoding="utf-8")
    assert "inside the block" in log
    assert "after the block" not in log


def test_a_log_file_that_cannot_be_opened_does_not_stop_the_code_that_logs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with logs_in_file(tmp_path / "missing" / "app.log"):
        get_logger("count").warning("Nowhere to write")

    assert "Nowhere to write" in capsys.readouterr().err  # logging reports the failed message


def test_a_file_of_another_app_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    other = tmp_path / "a.start"
    _StartMainView().save_state(other)
    monkeypatch.setattr("sys.argv", ["count", "-f", str(other)])

    with pytest.raises(ValueError, match=r"Invalid file extension: '\.start'"):
        Application(build_main_view=_CountMainView).run()


class _NotesModel(Model):
    """A model with data of its own, saved in the study beside the views' state."""

    data_name = "notes.txt"

    def __init__(self) -> None:
        self.notes = ""

    @override
    def save_data(self, path: Path) -> None:
        path.write_text(self.notes)

    @override
    def open_data(self, path: Path) -> None:
        self.notes = path.read_text()


def test_a_model_app_opens_the_model_s_data_of_its_study(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = _NotesModel()
    model.notes = "kept"
    study = tmp_path / "a.count"
    save_study(_CountMainView(), model, study)
    monkeypatch.setattr("sys.argv", ["count", "-f", str(study)])
    app = ModelApplication(build_main_view=_CountMainView, build_model=_NotesModel)

    app.run()

    assert app.model.notes == "kept"


@define_view
class _ButtonMainView(MainView):
    button: ButtonView = attrs.Factory(ButtonView)


def test_a_model_app_s_connect_gives_the_view_main_view_and_model_asked_for() -> None:
    app = ModelApplication(build_main_view=_ButtonMainView, build_model=Model)
    button = app.main_view.button
    given: list[tuple[object, ...]] = []

    @app.connect(view=button, signals=[button.clicked])
    def everything(*, view: ButtonView, main_view: _ButtonMainView, model: Model) -> None:
        given.append((view, main_view, model))

    @app.connect(view=button, signals=[button.clicked])
    def only_the_model(*, model: Model) -> None:
        given.append((model,))

    button.clicked.emit()

    assert [[id(value) for value in values] for values in given] == [
        [id(button), id(app.main_view), id(app.model)],
        [id(app.model)],
    ]


class _UnreadableCallback:
    """A callback whose signature can't be read, like some builtins'."""

    __signature__ = "unreadable"

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


@pytest.mark.parametrize("application", [Application, ModelApplication])
def test_a_callback_whose_signature_can_t_be_read_is_called_without_arguments(
    application: type[Application[_ButtonMainView]],
) -> None:
    app: Application[_ButtonMainView]
    if issubclass(application, ModelApplication):
        app = application(build_main_view=_ButtonMainView, build_model=Model)
    else:
        app = application(build_main_view=_ButtonMainView)
    button = app.main_view.button
    callback = _UnreadableCallback()
    app.connect(view=button, signals=[button.clicked])(callback)

    button.clicked.emit()

    assert callback.calls == 1


def test_the_supervisor_of_a_textual_app_keeps_its_start_off_the_terminal(tmp_path: Path) -> None:
    pytest.importorskip("textual")
    script = tmp_path / "app.py"
    script.write_text(_LOGGING_TEXTUAL_APP)

    result = _run_logging_textual_app(tmp_path, "--reload", script=str(script))

    assert "at loaded" not in result.stdout
    assert "Watching the Python files" in result.stdout
    assert result.stdout.count("Log messages written") == 1  # from the app shown, at its exit


def test_a_textual_app_refuses_a_log_file_it_cannot_write(tmp_path: Path) -> None:
    pytest.importorskip("textual")

    result = _run_logging_textual_app(tmp_path, "--log-file", "missing/app.log", check=False)

    assert result.returncode == 2
    assert "--log-file" in result.stderr
    assert "while shown" not in result.stdout


def test_a_textual_app_runs_and_warns_when_its_default_log_file_cannot_be_written(
    tmp_path: Path,
) -> None:
    pytest.importorskip("textual")
    (tmp_path / "composeui.log").mkdir()  # no file can be opened at this path

    result = _run_logging_textual_app(tmp_path)

    assert "No log file for this run" in result.stdout
    assert "while shown" not in result.stdout
    assert "at loaded" not in result.stdout
    assert "Logging error" not in result.stderr
    assert "after the app" in result.stdout
    assert "Log messages written" not in result.stdout


def test_checking_a_log_file_leaves_no_new_file_and_keeps_an_existing_one(tmp_path: Path) -> None:
    new = tmp_path / "new.log"
    existing = tmp_path / "existing.log"
    existing.write_text("kept", encoding="utf-8")

    check_writable(new)
    check_writable(existing)

    assert not new.exists()
    assert existing.read_text(encoding="utf-8") == "kept"


def _log_record(message: str) -> logging.LogRecord:
    return logging.LogRecord("count", logging.WARNING, __file__, 0, message, None, None)


def test_a_message_logged_as_the_block_ends_goes_to_the_output_without_reopening_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = io.StringIO()
    # named, not the logger's first handler: another one can come before it
    monkeypatch.setattr(_STREAM_HANDLER, "stream", output)
    path = tmp_path / "app.log"

    with logs_in_file(path):
        log_file = logging.getLogger("COMPOSEUI").handlers[-1]  # the one just added
    log_file.handle(_log_record("late message"))  # as a thread past the handlers' list does

    assert "late message" in output.getvalue()
    assert not path.exists()


def _small_log_file(path: Path) -> _LogFile:
    return _LogFile(path, maxBytes=50, backupCount=1, encoding="utf-8", delay=True)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can't rename a file left open")
def test_two_apps_sharing_a_log_file_keep_each_other_s_messages_when_it_rotates(
    tmp_path: Path,
) -> None:
    path = tmp_path / "app.log"
    first, second = _small_log_file(path), _small_log_file(path)

    for number in range(4):
        first.handle(_log_record(f"A{number}{'x' * 20}"))
        second.handle(_log_record(f"B{number}{'x' * 20}"))
    first.close()
    second.close()

    def names(file: Path) -> list[str]:
        return [line[:2] for line in file.read_text(encoding="utf-8").split()]

    # which of the two files holds each one depends on the version of Python
    assert {"A2", "B2", "A3", "B3"} <= {*names(path), *names(tmp_path / "app.log.1")}


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can't delete a file left open")
def test_a_log_file_deleted_while_in_use_is_created_again_when_it_is_full(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    log_file = _small_log_file(path)
    log_file.handle(_log_record("x" * 60))
    path.unlink()

    log_file.handle(_log_record("after the deletion"))
    log_file.close()

    assert "after the deletion" in path.read_text(encoding="utf-8")


def test_a_log_file_that_another_app_keeps_open_goes_on_without_rotating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "app.log"
    log_file = _small_log_file(path)

    def refuse(_source: str, _destination: str) -> None:
        raise PermissionError  # what Windows does

    monkeypatch.setattr(log_file, "rotate", refuse)
    for message in ("first" + "x" * 60, "second"):
        log_file.handle(_log_record(message))
    log_file.close()

    log = path.read_text(encoding="utf-8")
    assert "first" in log
    assert "second" in log
