"""Record runs of the web's real Log out as traces of `LogOut.tla`, for `everystate conform`.

Each run drives a web app with Starlette's test client, as a browser behind a login proxy
does. After each step, it reads the session's state from outside the code, and writes it with
the spec's variable names: a line of JSON per step. `check_specs.py` then asks everystate
whether the spec allows each run. A run that the code makes but the spec forbids means that
the spec no longer describes the code, which model checking alone can't see.

The steps are logged as states alone: the spec's actions are inside `Next`'s conjunction,
which everystate doesn't name.
"""

from __future__ import annotations

import json
import threading
from typing import TYPE_CHECKING, Any

from starlette.testclient import TestClient
from typing_extensions import Self, override

from composeui.core.application import WebSettings
from composeui.core.view import (
    ButtonView,
    DialogKind,
    DialogView,
    MainView,
    child,
    define_view,
)
from composeui.webcore._renderers.navigation import WebMainRenderer
from composeui.webcore.webapplication import WebApplication
from composeui.webcore.webrenderer import WebRenderer

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from starlette.applications import Starlette

    from composeui.core.jobs import Job
    from composeui.webcore.session import Answer, WebSession

_LOGOUT_URL = "/oauth2/sign_out?rd=%2F"
_SETTINGS = WebSettings(user_header="Remote-User", logout_url=_LOGOUT_URL)
_LOG_OUT = "/_composeui/log-out"
_POLL = "/_composeui/jobs"

#: holds the job of `_JobMainView` until a run lets it end
_RELEASE = threading.Event()


def _hold(_job: Job[None, None]) -> None:
    if not _RELEASE.wait(30):
        msg = "the run didn't let the job end"
        raise TimeoutError(msg)


@define_view
class _LogOutMainView(MainView):
    """Answers Log out as its `mode` says, one of the spec's `Choices`."""

    mode: str = "now"
    confirm: DialogView = child(DialogView, title="Log out?", kind=DialogKind.CONFIRM)
    other: ButtonView = child(ButtonView, text="Other")

    @override
    def on_log_out(self) -> None:
        if self.mode in {"now", "close"}:
            self._leave()
        elif self.mode in {"ask", "askclose"}:
            self.confirm.ask(self._leave)
        elif self.mode == "job":
            job = self.jobs.start(_hold)
            job.finished.connect(lambda _result: self.log_out())

    def _leave(self) -> None:
        if self.mode in {"close", "askclose"}:
            self.close()
        self.log_out()


class _LogOutApp(WebApplication[_LogOutMainView]):
    def __init__(self, mode: str) -> None:
        super().__init__(build_main_view=lambda: _LogOutMainView(mode=mode), settings=_SETTINGS)


class _Run:
    """One run of an app whose `on_log_out` does `mode`, written step by step."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.starlette: Starlette = _LogOutApp(mode).create_starlette_app()
        # what a browser sends from the app's page: a POST from elsewhere is refused
        # at a local address: the server refuses the client's own name, ``testserver``
        self.client = TestClient(
            self.starlette,
            base_url="http://127.0.0.1",
            headers={"Remote-User": "ada", "Sec-Fetch-Site": "same-origin"},
        )
        self.browser = "app"
        self.lines: list[dict[str, Any]] = []

    def __enter__(self) -> Self:
        self.client.__enter__()
        self.client.get("/")  # the page that the spec's run starts from
        self.lines.append({"state": {"mode": self.mode, **self._state()}})
        return self

    def __exit__(self, *exc_info: object) -> None:
        _RELEASE.set()  # a failed run lets its job end
        self.client.__exit__(*exc_info)

    @property
    def _session(self) -> WebSession | None:
        entries = self.starlette.state.sessions._entries  # noqa: SLF001 (read, as the spec's `session`)
        return next((entry.session for entry in entries.values()), None)

    @property
    def main_view(self) -> _LogOutMainView:
        session = self._session
        assert session is not None
        main_view = session.main_view
        assert isinstance(main_view, _LogOutMainView)
        return main_view

    def _state(self) -> dict[str, Any]:
        """Read the spec's variables; a dropped session's are unconstrained."""
        session = self._session
        state: dict[str, Any] = {"browser": self.browser}
        if session is None:
            return {**state, "session": "dropped"}
        main_view = session.main_view
        renderer = main_view.renderer
        assert isinstance(renderer, WebMainRenderer)
        assert isinstance(main_view, _LogOutMainView)
        # the log-out jobs whose thread runs: each leaves `_running` as its thread ends
        jobs = session._log_out_jobs & main_view.jobs._running  # noqa: SLF001 (read, as the spec's `jobs`)
        asks = "close" if main_view.mode == "askclose" else "plain"
        return {
            **state,
            "session": "live",
            "flag": renderer.is_logging_out,
            "closed": renderer.is_closed,
            "asking": asks if main_view.confirm.is_visible else "no",
            "jobs": len(jobs),
        }

    def request(self, method: str, url: str, **kwargs: Any) -> None:
        """Send a request of the page, and log where its answer sends the page."""
        answer = self.client.request(method, url, follow_redirects=False, **kwargs)
        # a refused request changes nothing: the run would only show states that stay
        if answer.status_code not in {200, 303}:
            msg = f"{method} {url} answered {answer.status_code}"
            raise RuntimeError(msg)
        left = answer.headers.get("hx-redirect") or answer.headers.get("location")
        self.browser = "proxy" if left == _LOGOUT_URL else "app"
        self.lines.append({"state": self._state()})

    def log_out(self) -> None:
        self.request("POST", _LOG_OUT)

    def log_out_after_exit(self) -> None:
        """Click Log out as another tab's Exit ends the session, once the request found it."""
        session = self._session
        assert session is not None
        clicked = session.log_out_clicked

        def exit_first() -> Answer:
            store = self.starlette.state.sessions
            store.drop(next(iter(store._entries)))  # noqa: SLF001 (its only session)
            self.lines.append({"state": self._state()})
            return clicked()

        session.log_out_clicked = exit_first  # type: ignore[method-assign]
        self.log_out()

    def click(self, view: ButtonView | DialogView, event: str) -> None:
        renderer = view.renderer
        assert isinstance(renderer, WebRenderer)
        self.request("POST", f"/_composeui/widget/{renderer.widget_id}", data={"event": event})

    def saved_study(self) -> bytes:
        """Get the study as Save would, a read that the spec doesn't see."""
        study: bytes = self.client.get("/_composeui/state").content
        return study

    def open_file(self, study: bytes | None = None) -> None:
        """Pick `study` with Open, or a file of another type, which Open refuses.

        The page stays either way, as the answer swaps the views, unless it leaves.
        """
        renderer = self.main_view.file_menu.open_file.renderer
        assert isinstance(renderer, WebRenderer)
        file = (
            ("study.txt", b"{}") if study is None else (f"study{self.main_view.extension}", study)
        )
        self.request(
            "POST", "/_composeui/state", files={"file": file}, data={"trigger": renderer.widget_id}
        )

    def end_job(self) -> None:
        """Let the job end, and log its end once its thread is over, its callback run."""
        ended = threading.Event()
        _RELEASE.set()
        self.main_view.jobs.after_workers(ended.set)
        if not ended.wait(30):
            msg = "the job's thread didn't end"
            raise TimeoutError(msg)
        _RELEASE.clear()
        self.lines.append({"state": self._state()})

    def write(self, path: Path) -> None:
        path.write_text("".join(json.dumps(line) + "\n" for line in self.lines), "utf-8")


def _now(run: _Run) -> None:
    run.log_out()
    run.request("GET", "/")  # back from the proxy


def _stay(run: _Run) -> None:
    run.log_out()
    run.click(run.main_view.other, "click")


def _ask(run: _Run) -> None:
    confirm = run.main_view.confirm
    run.log_out()
    run.click(confirm, "reject")
    run.log_out()
    run.click(confirm, "accept")
    run.request("GET", "/")


def _ended_meanwhile(run: _Run) -> None:
    """Click Log out as the session ends: the page leaves, without the app's question."""
    run.log_out_after_exit()
    run.request("GET", "/")


def _job(run: _Run) -> None:
    run.log_out()
    run.request("GET", _POLL)
    run.log_out()  # under way: does nothing
    run.end_job()
    run.request("GET", _POLL)
    run.request("GET", "/")


def _job_then_log_out(run: _Run) -> None:
    """Click Log out again once the job's callback logged out, before the poll."""
    run.log_out()
    run.end_job()
    run.log_out()
    run.request("GET", "/")
    run.click(run.main_view.other, "click")


def _job_then_page(run: _Run) -> None:
    """Reload the page once the job's callback logged out, before the poll."""
    run.log_out()
    run.end_job()
    run.request("GET", "/")
    run.request("GET", "/")


def _job_then_open(run: _Run) -> None:
    """Pick a file with Open once the job's callback logged out, before the poll."""
    run.log_out()
    run.end_job()
    run.open_file()
    run.request("GET", "/")


def _job_then_open_study(run: _Run) -> None:
    """Open a study once the job's callback logged out, before the poll."""
    study = run.saved_study()
    run.log_out()
    run.end_job()
    run.open_file(study)
    run.request("GET", "/")


#: each run: the app's `mode`, its steps, and whether its page leaves for the proxy
RUNS: dict[str, tuple[str, Callable[[_Run], None], bool]] = {
    "now": ("now", _now, True),
    "close": ("close", _now, True),
    "stay": ("stay", _stay, False),
    "ask": ("ask", _ask, True),
    "askclose": ("askclose", _ask, True),
    "ended-meanwhile": ("ask", _ended_meanwhile, True),
    "job": ("job", _job, True),
    "job-then-log-out": ("job", _job_then_log_out, True),
    "job-then-page": ("job", _job_then_page, True),
    "job-then-open": ("job", _job_then_open, True),
    "job-then-open-study": ("job", _job_then_open_study, True),
}


def record(folder: Path) -> list[Path]:
    """Write each run of `RUNS` into `folder`, a trace each; get their paths."""
    paths: list[Path] = []
    for name, (mode, steps, leaves) in RUNS.items():
        _RELEASE.clear()
        with _Run(mode) as run:
            steps(run)
        # a run that doesn't do what it's for shows only states that the spec allows anyway
        if any(line["state"]["browser"] == "proxy" for line in run.lines) != leaves:
            msg = f"the run {name} didn't {'leave' if leaves else 'stay'}"
            raise RuntimeError(msg)
        path = folder / f"{name}.jsonl"
        run.write(path)
        paths.append(path)
    return paths
