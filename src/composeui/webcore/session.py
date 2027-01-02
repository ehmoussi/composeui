"""One `MainView` per browser session, kept in memory, or on disk while it's idle.

A session is identified by a random id stored in Starlette's signed session cookie.
Every tab of a browser shares that cookie. So they share one session (and one app
state), the way two windows on the same document would. Different browsers or users
get their own. State lives in this process only: a restart starts every session over,
except with ``--reload``, whose server keeps them across its restarts (`SessionStore`).
"""

from __future__ import annotations

import contextlib
import enum
import functools
import itertools
import logging
import math
import re
import secrets
import shutil
import tempfile
import threading
import time
import unicodedata
import weakref
from collections import OrderedDict
from contextvars import ContextVar
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Callable, Final, NamedTuple, Protocol
from urllib.parse import urlencode

import attrs
from markupsafe import Markup

from composeui.core._files import partial_path, scratch_directory
from composeui.core._json import UnsavableStateError
from composeui.core._turns import EndlessWaitError
from composeui.core._views.dialogs import dialogs_in
from composeui.core._views.files import MAX_DROP_ENTRIES, PathInputMixin, _publish
from composeui.core._views.main import session_views
from composeui.core.application import WebSettings
from composeui.core.backend import GivenBackError, emit_if_made, window_title
from composeui.core.model import InvalidStateError
from composeui.core.reactivity import batch, stop_reactions
from composeui.core.registry import RendererType
from composeui.core.reload import load_reloaded_state, save_reloaded_state
from composeui.core.study import (
    UNSAVABLE_MESSAGE,
    has_data,
    noting_opened,
    open_named_study,
    save_study,
    unpacked_size,
)
from composeui.core.view import (
    ConsoleView,
    FilePathInputMixin,
    FileUploadMixin,
    LogType,
    SourceTableView,
    TableMixin,
    UploadedFile,
    View,
    join_text,
)
from composeui.core.webwidget import NO_NEEDS, PageNeeds
from composeui.webcore._renderers.actions import WebActionRenderer
from composeui.webcore._renderers.charts import (
    WebChartRenderer,
    WebHeatmapRenderer,
    WebPieChartRenderer,
)
from composeui.webcore._renderers.content import WebConsoleRenderer, WebImageRenderer
from composeui.webcore._renderers.files import (
    FILE_PATH_INPUT_ROLE,
    FILE_UPLOAD_ROLE,
    WebFilePathInputRenderer,
    WebFileUploadRenderer,
)
from composeui.webcore._renderers.graphics import WebMeshRenderer
from composeui.webcore._renderers.navigation import WebMainRenderer, page_path, theme_menu_html
from composeui.webcore._renderers.tables import WebSourceTableRenderer, WebTableRenderer
from composeui.webcore.changes import collect_dirty
from composeui.webcore.downloads import downloads_marker
from composeui.webcore.markup import Html
from composeui.webcore.order import AnswerOrder, AnswerReport, PostOrder, SentChanges
from composeui.webcore.page import (
    NO_LINKS,
    file_progress,
    follows_only,
    jobs_poller,
    page_marker,
)
from composeui.webcore.rendertarget import (
    FieldIds,
    RenderTarget,
    rendering_into,
)
from composeui.webcore.sessionfolder import (
    BROWSER_NAME,
    SEEN_NAME,
    UPLOADS_FOLDER_NAME,
    USER_NAME,
    FolderLock,
    claim,
    folder_key,
    read_seen,
    read_user,
    write_seen,
    write_user,
)
from composeui.webcore.stale import BUSY_MESSAGE, connection_notice
from composeui.webcore.uploads import (
    DEFAULT_SETTINGS,
    MAX_UPLOAD_FILES,
    UploadRefusal,
    study_free_disk,
    study_limit,
)
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    _own_renderers,
    render_dirty,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence

    from composeui.core.jobs import Job
    from composeui.core.model import Model
    from composeui.core.view import DownloadedFile, MainView, Router
    from composeui.webcore.downloads import Downloads, OpenedUrl
    from composeui.webcore.streaming import Stream
    from composeui.webcore.uploads import ReceivedFile


#: the windows of a large table's rows read at once, under the session's lock, to send them
_SENT_CHUNKS = 10
#: how many times the largest study file (`study_limit`) its archive may unpack to: its
#: database compresses well
_UNPACKED_TIMES = 20
#: the longest name of an upload's copy
_MAX_FILE_NAME_LENGTH = 200
#: the file of a saved session that names the directory of its uploads
_UPLOADS_NAME = "uploads"
#: the file of a study that Open received, in a directory of its own
_STUDY_NAME = "study"
#: the suffix of a session's directory being saved, renamed without it once complete
_PARTIAL_SUFFIX = ".partial"

LOGGER = logging.getLogger("COMPOSEUI")


def _parts_to_send(renderer: WebRenderer[Any]) -> Mapping[str, Any]:
    """Get the renderer's `changed_parts`, or the whole if reading them raises."""
    try:
        return renderer.changed_parts()
    except Exception:  # noqa: BLE001 (its drawing raises it again, and that one is told)
        return {}


def safe_filename(name: str) -> str:
    """Reduce `name` to letters, digits, `.`, `_` and `-`, safe in a response header."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.") or "state"


#: the names Windows gives its devices, in any case and with any type: "NUL.csv" is no file
_DEVICE_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        "conin$",
        "conout$",
        # its ports, with a digit, also a superscript one: "COM¹"
        *(f"{port}{n}" for port in ("com", "lpt") for n in [*"123456789", *"¹²³"]),
    }
)


def _base_name(filename: str) -> str:
    """Get a sent file's name without its folders: the browser sends none, a crafted post may.

    The same on every system: not `Path`'s, which on Windows reads ``a:b.shp`` as the file
    ``b.shp`` of a drive.
    """
    return re.split(r"[/\\]", filename)[-1]


def _sent_suffix(filename: str) -> str:
    """Get the type of a sent file's name, in lowercase, read the same on every system."""
    return PurePosixPath(_base_name(filename)).suffix.lower()


def _upload_name(filename: str) -> str:
    """Get the name that keeps the file the user named `filename`: safe, short, of its type.

    Neither a hidden file's name, which the server's file lists leave out, nor a device's.
    """
    suffix = _sent_suffix(filename)
    name = safe_filename(_base_name(filename))
    # a name of other letters alone, e.g. "データ.csv", would lose its type
    if not name.lower().endswith(suffix):
        name = safe_filename(f"upload{suffix}")
    # a system's limit is near 255 bytes; the end of the name holds its type
    name = name[-_MAX_FILE_NAME_LENGTH:]
    if name.startswith(".") or name.split(".")[0].lower() in _DEVICE_NAMES:
        name = "upload-" + name[-(_MAX_FILE_NAME_LENGTH - len("upload-")) :]
    return name


#: what a portable file's name never holds: Windows refuses these, a path splits at `/`
_NOT_IN_NAMES = frozenset('<>:"/\\|?*')


def _own_name(filename: str) -> str:
    """Get the name that keeps one of several files the user gave together: their own, if safe.

    A file of such a choice can name another one, so its name stays as the user's when every
    system can hold it, and else becomes `_upload_name`'s. Never a hidden file's name, a
    device's, or one of a control character.
    """
    name = _base_name(filename)
    stem = name.split(".")[0].rstrip(" ").lower()
    if (
        name == ""
        or len(name.encode()) > _MAX_FILE_NAME_LENGTH
        or name.startswith(".")
        or name.endswith((" ", "."))
        or stem in _DEVICE_NAMES
        or any(char in _NOT_IN_NAMES or unicodedata.category(char) == "Cc" for char in name)
    ):
        return _upload_name(filename)
    return name


def _same_name_key(name: str) -> str:
    """Get what two names share when one folder can't hold both: case or accents written apart."""
    return unicodedata.normalize("NFC", name).casefold()


def _keep_in_folder(
    folder: Path, name: str, received: Path, is_held: Callable[[Path], bool]
) -> Path:
    """Move `received` into `folder`, the app's, as `name`, numbered if taken; get its path.

    A name is taken by a file, or by a path `is_held` says a widget holds: a file gone from
    under a cell's path would come back with other content, and no edit would say so. The
    name is taken first, by an empty file: two uploads of one name, from two sessions,
    never get the same. The file is written beside it, then replaces it: the name holds
    nothing, then the whole file, never a part of it.
    """
    folder = folder.expanduser()
    stem, suffix = Path(name).stem, Path(name).suffix
    path, number = folder / name, 1
    while True:
        try:
            if not is_held(path):
                path.open("xb").close()
                break
        except FileExistsError:
            pass
        path = folder / f"{stem}-{number}{suffix}"
        number += 1
    try:
        with partial_path(path) as partial:
            shutil.move(str(received), str(partial))
            _publish(partial, path)  # with the mode the folder gives a new file
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _no_path(_path: Path) -> bool:
    return False


def _views(main_view: MainView) -> Iterator[View]:
    """Get the views of `main_view`'s tree, it included, its dialogs' too."""
    views: list[View] = [main_view]
    while len(views) > 0:
        view = views.pop()
        yield view
        views.extend(view.children_views)


def _saved_uploads(file: Path, uploads_folder: Path | None) -> Path | None:
    """Get the uploads' directory that a saved session names, only if it's one of ours.

    Ours: in `uploads_folder`, a session folder's, else in the system's temporary folder.
    """
    if not file.exists():
        return None
    path = Path(file.read_text(encoding="utf-8"))
    parent = scratch_directory() if uploads_folder is None else uploads_folder
    is_ours = path.parent == parent and path.name.startswith("composeui-")
    return path if is_ours and path.is_dir() and not path.is_symlink() else None


def _holds_upload(view: object) -> bool:
    # an `object`: from Python 3.13, mypy finds the `__replace__` of attrs' `View` and
    # mixin incompatible, so a view that is both looks impossible to it
    return isinstance(view, FileUploadMixin) and view.file is not None


def _upload_of(paths: Sequence[Path], uploads: Path | None, widget_id: str) -> Path | None:
    """Get the directory of an upload's files at `paths`, only if it's one of `uploads`' own.

    Ours: ``uploads / widget id / directory``, as `_upload_directory` makes it for a field
    of `widget_id`'s kind (its id's last part), holding the files.
    """
    directory = paths[0].parent
    field = directory.parent
    is_ours = (
        uploads is not None
        and field.parent == uploads
        and ".." not in directory.parts
        and field.name.rsplit("-", 1)[-1] == widget_id.rsplit("-", 1)[-1]
        and not field.is_symlink()
        and not directory.is_symlink()
        and directory.is_dir()
    )
    if not is_ours:
        return None
    for path in paths:
        if path.parent != directory or path.is_symlink() or not path.is_file():
            return None
    return directory


class _SavedUpload(NamedTuple):
    """A file field's path or files that a restored session may hold (`_hold_saved_uploads`)."""

    widget_id: str
    paths: Sequence[Path]
    #: the upload view holding the files; None for a path field's path, which stays as it is
    view: _UserFiles | None


def _saved_path(widget_id: str, path: Path | None) -> _SavedUpload | None:
    # None for a path the user typed, or picked on the server
    return None if path is None else _SavedUpload(widget_id, (path,), None)


def _saved_files(widget_id: str, view: _UserFiles) -> _SavedUpload | None:
    if not any(file.is_temporary for file in view.files):  # none, or the app's own files
        return None
    return _SavedUpload(widget_id, [file.path for file in view.files], view)


class _UserFiles(Protocol):
    """An upload view: the files that the user gave it last."""

    files: tuple[UploadedFile, ...]

    def clear(self) -> None: ...


class _HeldUpload(NamedTuple):
    """The directory of a file field's upload, which the session removes once let go."""

    directory: Path
    #: the upload view holding it, which lets it go once it holds other files or is gone; None
    #: for a path field's, held until the field's next upload
    view: weakref.ref[_UserFiles] | None

    def is_let_go(self) -> bool:
        """Tell whether the upload view no longer holds the upload: another one, none, or gone."""
        if self.view is None:
            return False
        view = self.view()
        return view is None or not view.files or view.files[0].path.parent != self.directory


def _is_counted(widget_id: str) -> bool:
    """Tell whether a widget's id is a number of the session's counter, not a field's."""
    return widget_id.startswith("cui-0")


def _held(directory: Path, view: _UserFiles | None) -> _HeldUpload:
    return _HeldUpload(directory, None if view is None else weakref.ref(view))


class _ShownFolders:
    """Those of some upload folders that the paths seen name: their folder, or a path in it."""

    def __init__(self, folders: Iterable[Path]) -> None:
        self._folders = {folder.resolve(): folder for folder in folders}
        # the names, which `mkdtemp` made unique, in one pattern: a test of a cell costs the
        # same for any number of folders, such as those that a long job holds
        names = sorted(re.escape(folder.name) for folder in self._folders.values())
        self._names = re.compile("|".join(names))
        self.shown: set[Path] = set()

    def see(self, path: Path | None) -> None:
        """See a path that a view shows: resolved, as `..` and links lead to the same file."""
        if path is None or "\0" in str(path):
            # a text with a null byte names no file: `resolve` raises, or not, as on Windows with
            # Python 3.14
            return
        # a path that can't be resolved shows no folder, such as a loop of links (RuntimeError
        # before Python 3.13)
        with contextlib.suppress(OSError, ValueError, RuntimeError):
            resolved = path.resolve()
            self.shown.update(
                self._folders[candidate]
                for candidate in (resolved, resolved.parent)
                if candidate in self._folders
            )

    def see_cells(self, table: TableMixin) -> None:
        """See the paths of a table's path cells, of any column: `cell_widget` may give one.

        Only a cell whose text has a folder's name: the other cells, of a large table too, cost
        a test of their text, not a path and its widget.
        """
        # a test of each cell's text, without a loop of Python's: a table without the names,
        # as most are, costs only it
        if not any(map(self._names.search, itertools.chain.from_iterable(table.rows))):
            return
        for row, cells in enumerate(table.rows):
            for column, text in enumerate(cells):
                if self._names.search(text) is not None:
                    widget = table.cell_widget(row, column)
                    if widget is not None and widget.kind.is_path:
                        self.see(widget.path(text))


class AddressChange(enum.Enum):
    """What the browser's history does with a new address."""

    #: another page: a new entry, which Back leaves
    NEW_ENTRY = enum.auto()
    #: another page in place of the current entry (`Router.navigate`'s `replace`)
    SAME_ENTRY = enum.auto()
    #: the same page, whose views show something else (`address_views`): the current entry
    #: takes it, and the page has nothing to load
    SAME_PAGE = enum.auto()


class Moved(NamedTuple):
    """The new address of the page, which the browser's history takes."""

    path: str
    change: AddressChange


class _PageParts(NamedTuple):
    """What the page shows apart from its widgets, as last sent."""

    language: str
    #: the app's name, in the header
    title: str
    #: the title of the browser's tab, with `MainView.app_status`
    tab_title: str
    #: the jobs' poller
    poller: Markup


class _Shown(NamedTuple):
    """What the address of the page shown holds."""

    #: "" for an app without pages
    route: str
    query: dict[str, str]
    #: the state of the views in it (`address_views`)
    views: dict[str, str]

    @property
    def path(self) -> str:
        """Get the address."""
        query = {**self.query, **self.views}
        return page_path(self.route, query) if self.route else f"/?{urlencode(query)}".rstrip("?")


class Answer(NamedTuple):
    """What a request gets back: the fragments of what changed, and what goes with them."""

    body: str
    #: the page's new address, such as that of the page that the request navigated to; None:
    #: the same one
    moved: Moved | None
    #: its place among the answers to its page, in the order that the session made them (see
    #: `ANSWER_HEADER`); None for a request that names no page
    number: int | None
    #: where the page goes instead of showing it: the logout address (`WebSession.take_log_out`),
    #: or a new session's page once the app closed this one; else None
    leaves_to: str | None


class Departure(NamedTuple):
    """How a session ended with an answer to one of its pages, such as Exit's."""

    #: the page that the answer takes away (`page_of`)
    page: str
    #: where it goes (`Answer.leaves_to`)
    url: str


class SessionEndedError(Exception):
    """A request got its session's lock once the session had ended, such as by another tab's Exit.

    Or once Exit's answer was made, which drops the session. The request does nothing: the
    session's model is closed, or about to be. Its route answers as without a session.
    """


class FreedWidgetError(Exception):
    """A request names a widget of a page that the session freed (`WebSettings.kept_pages`).

    The page that sent it shows what the session no longer does: it reloads.
    """


#: How many pages each router keeps built by default (`WebSettings.kept_pages`).
_KEPT_PAGES: Final = WebSettings().kept_pages
#: The session that the request running holds (`WebSession.held`), in its threads too.
_HOLDING: ContextVar[WebSession | None] = ContextVar("composeui_web_holding", default=None)
#: The id of the page that the request running answers (`answering`), in its threads too.
_ANSWERED_PAGE: ContextVar[str | None] = ContextVar("composeui_web_answered_page", default=None)
#: What that page says of the answers that it got before.
_ANSWER_REPORT: ContextVar[AnswerReport | None] = ContextVar(
    "composeui_web_answer_report", default=None
)


@contextlib.contextmanager
def answering(page: str | None, report: AnswerReport | None = None) -> Iterator[None]:
    """Have the answers that the block makes numbered among those of `page`; None: no number.

    They also bring again what the answers that the page lost brought: `report` names them.
    """
    token = _ANSWERED_PAGE.set(page)
    report_token = _ANSWER_REPORT.set(report)
    try:
        yield
    finally:
        _ANSWER_REPORT.reset(report_token)
        _ANSWERED_PAGE.reset(token)


class WebSession(RenderTarget):
    """A session's view tree, rendered once and then driven by its browser's requests.

    Its page logs the user out at `logout_url` (`MainView.log_out`), if any.
    """

    def __init__(  # noqa: PLR0913 (each sets how the session lives, by its name)
        self,
        main_view: MainView,
        model: Model | None = None,
        uploads_folder: Path | None = None,
        logout_url: str | None = None,
        field_ids: FieldIds | None = None,
        *,
        kept_pages: int | None = _KEPT_PAGES,
        page_needs: PageNeeds = NO_NEEDS,
        settings: WebSettings = DEFAULT_SETTINGS,
    ) -> None:
        """Render `main_view`, its views in fields numbered by `field_ids`, the app's.

        Without `field_ids`, by its own (`FieldIds`). Each router keeps the widgets of the
        last `kept_pages` pages shown, all of them with None (`WebSettings.kept_pages`).
        """
        super().__init__(FieldIds(main_view) if field_ids is None else field_ids, main_view)
        self.main_view = main_view
        self.page_needs = page_needs
        self.settings = settings
        self._kept_pages = kept_pages
        #: where `_uploads` is made: a session folder's, so that uploads outlive the server,
        #: else (None) the system's temporary folder
        self._uploads_folder = uploads_folder
        # held here: the signals giving it to callbacks only keep a weak reference
        self.model = model
        #: where the file path fields' uploads are kept, made by the first one
        self._uploads: Path | None = None
        #: the upload that each file field holds, by its widget's id
        self._held_uploads: dict[str, _HeldUpload] = {}
        #: the directories of uploads that were replaced, removed once no job may read them
        self._replaced_uploads: list[Path] = []
        #: the directories that this session made for table cells' uploads: it removes only
        #: those (`_cell_upload_directory`). A table's folder may hold others, of the session
        #: before a wake or a ``--reload``, made by a table whose id another table took since
        self._cell_uploads: set[Path] = set()
        #: removes the study that Open received last, if it's still there: it waits for the
        #: answer to Open's question
        self._remove_study: Callable[[], object] | None = None
        #: the jobs that the last Log out's `on_log_out` started: while one runs, Log out is
        #: under way, and another click on it does nothing
        self._log_out_jobs: set[Job[Any, Any]] = set()
        #: an answer made since the app closed the session (`closed`) drops it as it goes out
        self.is_leaving = False
        #: a page of it loaded
        self._has_loaded = False
        #: the page that this answer takes away; None for one that names none
        self.departure: Departure | None = None
        #: the order of each page's posts, which the routes handle in it
        self.post_order = PostOrder()
        #: how many studies the user opened: a post read before one, handled after it, is late
        self.studies_opened = 0
        #: the requests that take a while outside the session's lock (an upload's body, a
        #: CSV's stream): the session isn't saved to disk under them (`can_hibernate`)
        self._held = 0
        self._held_lock = threading.Lock()
        #: when the last request that held it ended (`time.monotonic`): it's idle from then
        self.held_until = 0.0
        #: the downloads being written (`StreamContent`), stopped when the session ends;
        #: under `_held_lock`
        self._streams: set[Stream] = set()
        #: the source of each large table as a study left it (`loaded`), which a study
        #: opened again gives again: one that the app gave since (e.g. from the user's file)
        #: can't be saved (`can_hibernate`)
        self._loaded_sources: list[tuple[SourceTableView, object]] = []
        self._note_loaded_sources()
        #: the widgets that the last answers couldn't draw, by id (`_render_changes`), and the ids
        #: of those that the user was told of
        self._undrawn: dict[str, WebRenderer[Any]] = {}
        self._told_undrawn: set[str] = set()
        #: ids of the dialogs whose delete was in an answer that couldn't be drawn
        self._undeleted: set[str] = set()
        #: `loaded` was emitted: the sources are noted again once its reactions are done
        self._is_loaded_again = False
        main_view.loaded.connect(self._mark_loaded_again)
        # to the end: once the main view is rendered, a job that the app's build started hands
        # over what it changes, on its thread
        with self.lock:
            with rendering_into(self), self.numbering_fields():
                main_view.render(RendererType.WEB)
                assert isinstance(main_view.renderer, WebMainRenderer)  # the web's main renderer
                main_view.renderer.logout_url = logout_url
                for view in main_view.children_views:  # which no renderer adopts
                    for renderer in _own_renderers(view):
                        renderer.check_session(self)
            #: the route and query of the page at the browser's address: a response that
            #: brings another page puts its address in the history (`_moved_to`)
            self._address: _Shown | None = self._shown()
            #: a navigation since the browser's address was set adds an entry to the history,
            #: rather than replace its current one (`Router.navigate`'s `replace`)
            self._adds_entry = False
            router = self._router
            if router is not None:
                router._settled.append(self._note_navigated)  # noqa: SLF001 (the web's history)
            #: the language, titles and jobs' poller that the page shows, as the last page or
            #: answer sent them: each answer sends those that changed since (`_changed_parts`),
            #: whatever changed them, such as a job's callback or Save's action, whose answer is a
            #: file. None once an answer was lost, which may have brought any of them
            self._page_parts: _PageParts | None = self._parts()
            #: from 1 again in a session woken: its page loads again (`page_tag`)
            self._answer_order = AnswerOrder()

    def _mark_loaded_again(self) -> None:
        self._is_loaded_again = True

    def _note_loaded_sources(self) -> None:
        """Note the large tables' sources, as a study left them: a wake gives them again."""
        self._is_loaded_again = False
        self._loaded_sources = [
            (view, view.source)
            for view in _views(self.main_view)
            if isinstance(view, SourceTableView)
        ]

    @contextlib.contextmanager
    def held(self) -> Iterator[None]:
        """Keep the session in memory while a request runs the block, e.g. an upload's.

        And the widgets of the pages left, until the request ends: it may name one
        (`_settle_pages`).
        """
        before = _HOLDING.get()
        _HOLDING.set(self)
        try:
            with self._counted():
                yield
        finally:
            _HOLDING.set(before)

    @contextlib.contextmanager
    def _counted(self) -> Iterator[None]:
        # not the session's lock: an async route takes it, and a callback may hold that one
        with self._held_lock:
            self._held += 1
        try:
            yield
        finally:
            with self._held_lock:
                self._held -= 1
                self.held_until = time.monotonic()

    @property
    def is_held(self) -> bool:
        """Whether a request holds the session (`held`): it isn't idle, however long it takes."""
        with self._held_lock:
            return self._held > 0

    @property
    def _is_held_by_another(self) -> bool:
        """Whether a request other than the one running holds the session (`held`)."""
        own = 1 if _HOLDING.get() is self else 0
        with self._held_lock:
            return self._held > own

    @contextlib.contextmanager
    def streaming(self, stream: Stream) -> Iterator[None]:
        """Stop `stream` if the session ends while the block runs, or has ended."""
        # the order of `close`: it sets `has_ended`, then stops those it finds here
        with self._held_lock:
            self._streams.add(stream)
            has_ended = self.has_ended
        if has_ended:
            stream.cancel()
        try:
            yield
        finally:
            with self._held_lock:
                self._streams.discard(stream)

    def can_hibernate(self) -> bool:
        """Tell whether `save_to` and `open_saved` give the session back as it is now.

        But for the app's setup, such as a link's `query`, which the app's code gives again, and
        a notification, which would come back without its timer.

        Not while it's at work: a job, a file the page hasn't fetched, a long request. Nor
        while it shows what its views' state and its model's data don't hold: a dialog's
        question, a large table's source given since `loaded` or `session_restored`, a
        console's text or an uploaded file in a view that the session doesn't keep
        (`session_views`), such as a `ListView`'s. Nor when the app says so
        (`MainView.can_hibernate`). A task that only waits for its next run doesn't count:
        waking emits `loaded`, whose callbacks start it again.
        """
        with self.lock:
            main_view = self.main_view
            jobs = main_view.jobs
            with self._held_lock:
                held = self._held > 0
            kept = {id(view) for _prefix, view in session_views(main_view)}
            return not (
                held
                or self.has_ended
                or self.closed
                or jobs.is_running
                or jobs.has_workers
                or len(self._downloads.tickets()) > 0
                or any(dialog.is_visible for dialog in dialogs_in(main_view))
                or any(view.source is not source for view, source in self._loaded_sources)
                or any(
                    id(view) not in kept
                    and (_holds_upload(view) or (isinstance(view, ConsoleView) and view.text != ""))
                    for view in _views(main_view)
                )
                or not main_view.can_hibernate()
            )

    def suspend(self) -> None:
        """Release the session's model, keeping its uploads: `save_to` saved it, to wake.

        It removes the study that waits for the answer to Open's question: none comes any more.
        """
        with self.lock:
            self.has_ended = True
            self.tell_watchers()
            if self._remove_study is not None:
                self._remove_study()
            # weak references would free them too, but only once collected
            stop_reactions(self.main_view)
            # not `drop`, nor `cancel`, which stops the repeating tasks: their signals would run
            # the app's code in another session's request
            self.main_view.jobs._cancel_runs()  # noqa: SLF001 (the session's own end)
            if self.model is not None:
                self.model.close()

    def close(self) -> None:
        """Release the session's model (e.g. its database file) and its uploads; it's dropped.

        Its downloads being written stop.
        """
        with self.lock:
            self.suspend()
            with self._held_lock:
                streams = list(self._streams)
            for stream in streams:
                stream.cancel()
            if self._uploads is not None:
                # a job may still read them, even dropped: its thread goes on
                self.main_view.jobs.after_workers(
                    functools.partial(shutil.rmtree, self._uploads, ignore_errors=True)
                )
                self._uploads = None
                self._held_uploads.clear()
                self._replaced_uploads.clear()
                self._cell_uploads.clear()

    @property
    def closed(self) -> bool:
        """Whether the app asked to close (`MainView.close()`, e.g. the Exit action)."""
        renderer = self.main_view.renderer
        return isinstance(renderer, WebMainRenderer) and renderer.is_closed

    def log_out_clicked(self) -> Answer:
        """Answer the user's Log out (`MainView.on_log_out`); returns what `handle_event` does.

        Ignored while a job that the last one's `on_log_out` started runs, and once the app
        asked to log out (`MainView.log_out`), until the page leaves, also while the answer that
        sends it away may be lost: a second `on_log_out`'s job would log out again once the user
        is back from the proxy.
        """
        with self.lock:
            self._check_not_ended()
            # a job leaves it as its thread ends: its callback runs then, on that thread
            running = self.main_view.jobs._running  # noqa: SLF001 (the session's own Log out)
            self._log_out_jobs &= running
            renderer = self.main_view.renderer
            # once the app asked to log out (e.g. that callback), this answer leaves: a
            # second `on_log_out` would start what the page doesn't wait for, e.g. a job
            # whose `log_out` sends the user back from the proxy
            leaving = isinstance(renderer, WebMainRenderer) and renderer.is_logging_out
            page = _ANSWERED_PAGE.get()
            if page is not None:
                leaving |= self._answer_order.is_departing(page, _ANSWER_REPORT.get())
            if self._log_out_jobs or leaving:
                return self._respond(lambda: None)  # still what changed, e.g. its outcome
            before = set(running)
            answer = self._respond(self.main_view.on_log_out)
            self._log_out_jobs = running - before
            return answer

    # modelled in specs/LogOut.tla, with the answers that call it (`routes.py`)
    def take_log_out(self) -> str | None:
        """Get where the page goes to log the user out, once the app asked (`MainView.log_out`).

        Once only: the page leaves with this answer, and the session's next page stays.
        """
        with self.lock:
            renderer = self.main_view.renderer
            if not isinstance(renderer, WebMainRenderer) or not renderer.is_logging_out:
                return None
            renderer.is_logging_out = False
            self._answer_order.forget_departures()
            return renderer.logout_url

    def _check_not_ended(self) -> None:
        """Raise `SessionEndedError` once the session ended, with its lock held.

        A request finds its session, then waits for the lock: Exit in another tab, whose
        answer closes the session, can hold it first. A check made before the request holds the
        lock proves nothing: the session can end after it.
        """
        if self.is_over:
            raise SessionEndedError

    def _check_not_closed(self) -> None:
        """Raise `SessionEndedError` as a page loads, also once the app closed the session.

        Such as a job's callback, after its page left: no answer drops the session. Not
        before its first page: an app that closes each session as it's built would have none.
        Nor once the app logged the user out too: this load goes to the logout address.
        """
        renderer = self.main_view.renderer
        leaving = isinstance(renderer, WebMainRenderer) and renderer.is_logging_out
        if self.closed and self._has_loaded and not leaving:
            self.is_leaving = True
        self._check_not_ended()

    @property
    def is_over(self) -> bool:
        """Whether the session ended, or ends with an answer on its way (`is_leaving`)."""
        return self.has_ended or self.is_leaving

    def _widget(self, widget_id: str) -> WebRenderer[Any] | None:
        """Get one of this session's widgets, to read it; None if it isn't one.

        A browser's event finds its widget with `_acting` instead, which checks that the
        page lets it act.
        """
        return self.renderers.get(widget_id)

    def _known(self, widget_id: str) -> WebRenderer[Any] | None:
        """Get one of this session's widgets, as `_widget`; raise `FreedWidgetError` if freed."""
        renderer = self._widget(widget_id)
        if renderer is None and self.is_freed(widget_id):
            raise FreedWidgetError
        return renderer

    def _acting(self, widget_id: str | None, event: str) -> WebRenderer[Any] | None:
        """Get the widget that a browser's `event` acts on; None if it isn't one of the session's.

        Raises `UnsupportedEventError` if the page doesn't let it act (`takes_events`), such
        as a widget disabled or hidden, or if it shows a message in the widget's place
        (`has_agreement`): a stale or crafted post can't reach it. Raises
        `FreedWidgetError` for one whose page was freed since the page showed it.
        """
        renderer = None if widget_id is None else self._known(widget_id)
        if renderer is not None:
            renderer.follow_view()
            if not (renderer.takes_events and renderer.has_agreement):
                raise UnsupportedEventError(renderer, event)
        return renderer

    def _study_action(self, widget_id: str | None, *, saves: bool) -> WebActionRenderer:
        """Get the Save or Save As (`saves`), else the Open, action that a post names.

        Raises `UnsupportedEventError` for any other widget, and for none: the page names
        the action, so a post without it is a crafted one, or one of a stale page.
        """
        renderer = self._acting(widget_id, "triggered")
        is_action = isinstance(renderer, WebActionRenderer) and (
            renderer.saves_study if saves else renderer.opens_study
        )
        if not is_action:
            raise UnsupportedEventError(renderer, "triggered")
        assert isinstance(renderer, WebActionRenderer)  # one of `is_action`'s
        return renderer

    def trigger_save(self, widget_id: str | None) -> bool:
        """Fire Save's own `triggered`, before the study is saved; False if it is refused.

        Save's answer is the file, which can't carry what the action changed: the changes
        wait in `pending`, and in the parts of the page (`_changed_parts`), for the next
        answer, as a job's do. The page asks for them once the file came. Refused
        when the post names no Save action that the page lets act, such as one disabled
        since the page showed it: a notification says that the study wasn't saved, and the
        action is drawn again.
        """
        with self.lock:
            self._check_not_ended()
            main_view = self.main_view
            with collect_dirty() as dirty:
                try:
                    action = self._study_action(widget_id, saves=True)
                except (UnsupportedEventError, FreedWidgetError):
                    shown = None if widget_id is None else self._widget(widget_id)
                    if shown is not None:
                        dirty[shown.widget_id] = shown  # as it now is
                    message = main_view.tr("Your study wasn't saved: Save isn't available now.")
                    main_view.notify(message, LogType.ERROR)
                    self.pending.update(dirty)
                    return False
                try:
                    self._apply(functools.partial(action.dispatch, "triggered", {}))
                except EndlessWaitError:
                    LOGGER.exception("A callback of Save failed: the study wasn't saved.")
                    raise
                finally:
                    self.pending.update(dirty)
                return True

    def save(
        self, widget_id: str | None, *, studies_opened: int | None = None
    ) -> tuple[str, bytes, str] | None:
        """Fire Save's own `triggered`, then return `save_state`'s study; None if it is refused.

        Once the study is ready, the main view emits `saved`. A study too large for Open
        downloads too, as the user may have no other copy, but isn't saved: a warning says so.

        Under one hold of the lock: Exit in another tab can't close the model between them.
        Refused too while a job's transaction waits for the page (`EndlessWaitError`), or when a
        field holds a value that a study can't: a notification says so. And refused when a study
        opened while the post waited (`studies_opened`, as in `handle_event`).
        """
        with self.lock:
            self._check_not_ended()
            if self._is_late(studies_opened):
                with collect_dirty() as dirty:
                    self._tell_late()
                self.pending.update(dirty)
                return None
            try:
                if not self.trigger_save(widget_id):
                    return None
                study, warning = self._study_file(is_save=True)
            except EndlessWaitError:  # in a callback of `triggered`, or as the data is copied
                with collect_dirty() as dirty:
                    self.main_view.notify(self.main_view.tr(BUSY_MESSAGE), LogType.ERROR)
                self.pending.update(dirty)
                return None
            except UnsavableStateError as error:
                LOGGER.error("The study can't be saved: %s", error)  # noqa: TRY400 (the field is enough)
                with collect_dirty() as dirty:
                    self.main_view.notify(self.main_view.tr(UNSAVABLE_MESSAGE), LogType.ERROR)
                self.pending.update(dirty)
                return None
            if warning is None:
                self._emit_saved()
            else:
                with collect_dirty() as dirty:
                    self.main_view.notify(warning, LogType.WARNING)
                self.pending.update(dirty)
            return study

    def _emit_saved(self) -> None:
        """Emit the main view's `saved`; what it changes waits for the next answer.

        An error, such as one of a callback, is logged: the study counts as saved, so its file
        still goes out.
        """
        with collect_dirty() as dirty:
            try:
                self._apply(functools.partial(emit_if_made, self.main_view, "saved"))
            except Exception:
                LOGGER.exception("The study is saved, but reacting to `saved` failed")
        self.pending.update(dirty)

    @property
    def _router(self) -> Router | None:
        renderer = self.main_view.renderer
        return renderer.router if isinstance(renderer, WebMainRenderer) else None

    def home_path(self) -> str | None:
        """Get the address of the first page; None for an app without pages."""
        router = self._router
        if router is None or len(router.pages) == 0:
            return None
        return page_path(router.pages[0].route)

    @staticmethod
    @contextlib.contextmanager
    def _sending_the_page() -> Iterator[None]:
        """Drop the fragments of what changes while the block runs: the whole page is sent next."""
        with collect_dirty() as dirty:
            yield
        for renderer in dirty.values():
            renderer.page_sent()

    def open_route(self, route: str, query: Mapping[str, str] | None = None) -> bool:
        """Show the page on `route` with `query`, as its address asks; False if no page has it."""
        with self.lock, self._sending_the_page():
            self._check_not_closed()
            router = self._router
            if router is None or not router.has_path(route):
                return False
            # what the address asks isn't the user's change
            with self.main_view._keeping_saved():  # noqa: SLF001 (the main view's study)
                router._navigate(route, query or {}, replace=False, is_address=True)  # noqa: SLF001 (an address, not a link)
            return True

    def open_home(self, query: Mapping[str, str]) -> None:
        """Have the views of an app without pages show what its address asks."""
        with self.lock, self._sending_the_page():
            self._check_not_closed()
            main_view = self.main_view
            with main_view._keeping_saved():  # noqa: SLF001 (the main view's study)
                main_view._views_address().open(query)  # noqa: SLF001 (the main view's own)

    def address_to_complete(self, query: Mapping[str, str]) -> str | None:
        """Get the page's address if `query`, that it was loaded with, names none of its views.

        They then stay as the user left them, such as in a new tab: the address must hold them.
        None for an address that names one, or whose views show what they start with.
        """
        shown = self._shown()
        if len(shown.views) == 0 or self.main_view._views_address().names(query):  # noqa: SLF001 (the main view's own)
            return None
        return self.url(shown.path)

    def _shown(self) -> _Shown:
        """Get what the address of the page shown holds."""
        router = self._router
        views = self.main_view._views_address().query()  # noqa: SLF001 (the main view's own)
        if router is None or len(router.pages) == 0:
            return _Shown("", {}, views)
        return _Shown(router.current_path, dict(router.current_query), views)

    def _note_navigated(self, adds_entry: bool) -> None:
        self._adds_entry = self._adds_entry or adds_entry

    def _take_adds_entry(self) -> bool:
        """Get whether a navigation since the last call adds an entry to the history."""
        adds_entry = self._adds_entry
        self._adds_entry = False
        return adds_entry

    def _moved_to(self) -> Moved | None:
        """Get the address of the page shown, if the browser's address is still another one.

        Whatever navigated: an event, or a job's callback that a poll brings. The caller's
        response puts it in the history, so it becomes the browser's address: as a new
        entry, unless each navigation since the last address had `replace`.
        """
        adds_entry = self._take_adds_entry()
        shown = self._shown()
        before = self._address
        if shown == before:
            return None
        self._address = shown
        if adds_entry:
            change = AddressChange.NEW_ENTRY
        elif before is not None and shown[:2] == before[:2]:
            change = AddressChange.SAME_PAGE
        else:
            change = AddressChange.SAME_ENTRY
        return Moved(shown.path, change)

    def page_html(self, reload_instance: str | None = None, style_links: Markup = NO_LINKS) -> str:
        """Get the whole page; with `reload_instance`, it reloads once its server restarts.

        It loads the app's stylesheets of `style_links`.
        """
        with self.lock:
            self._check_not_closed()
            self._has_loaded = True
            assert isinstance(self.main_view.renderer, WebMainRenderer)  # rendered when built
            self._catch_up()
            # the page draws them all, or fails
            self._undrawn.clear()
            self._told_undrawn.clear()
            self._undeleted.clear()
            for renderer in self.take_pending().values():
                renderer.page_sent()  # the whole page shows them
            for renderer in self.renderers.values():
                renderer.page_loads()
            self._page_parts = self._parts()
            self._address = self._shown()  # the page's own: it loads at its address
            self._settle_pages()
            self._take_adds_entry()
            return self.main_view.renderer.page_html(
                reload_instance, session_tag=self.page_tag, style_links=style_links
            )

    def save_to(self, directory: Path, *, code_edits: bool = True) -> None:
        """Save the session's study, its file and language, for `open_saved` to open.

        With `code_edits`, for a server whose code may have changed (`save_reloaded_state`).
        """
        with self.lock:
            save_reloaded_state(self.main_view, self.model, directory, code_edits=code_edits)
            if self._uploads is not None:
                (directory / _UPLOADS_NAME).write_text(str(self._uploads), encoding="utf-8")

    def open_saved(self, directory: Path) -> None:
        """Open what `save_to` saved, if it still fits the main view (else it's dropped)."""
        with self.lock, self._sending_the_page():
            self._uploads = _saved_uploads(directory / _UPLOADS_NAME, self._uploads_folder)
            # before `session_restored`: its callbacks read the uploads that the views hold
            load_reloaded_state(
                self.main_view, self.model, directory, before_restored=self._hold_saved_uploads
            )
            self._note_loaded_sources()  # also those that `session_restored` gave

    def _hold_saved_uploads(self) -> None:
        """Make each field's saved upload its upload again, if it's ours; else it holds none.

        Its folder is named after the widget's id of the previous session, which a field's
        view built again takes back unless the code changed (`FieldIds`): the field's next
        upload still replaces it. A field on a page not built yet takes its field's number
        as the page is built, which its claim names already. A folder that two fields name,
        such as a path the user copied from one to the other, is held by none: the next
        upload of either would remove the other's file.
        """
        claims: dict[Path, list[str]] = {}
        fields = list(self._saved_upload_fields())
        for field in fields:
            directory = _upload_of(field.paths, self._uploads, field.widget_id)
            if directory is not None:
                claims.setdefault(directory, []).append(field.widget_id)
            elif field.view is not None:
                field.view.clear()
        views = {field.widget_id: field.view for field in fields}
        for directory, widget_ids in claims.items():
            if len(widget_ids) == 1:
                self._held_uploads[widget_ids[0]] = _held(directory, views[widget_ids[0]])

    def _saved_upload_fields(self) -> Iterator[_SavedUpload]:
        """Get the file fields holding a path or the user's files, built or not.

        One on a page not built yet with the id that its field's number gives it as the page is
        built (`FieldIds`).
        """
        for widget_id, renderer in list(self.renderers.items()):
            found = None
            if isinstance(renderer, WebFilePathInputRenderer):
                found = _saved_path(widget_id, renderer.path)
            elif isinstance(renderer, WebFileUploadRenderer):
                found = _saved_files(widget_id, renderer.upload_view)
            if found is not None:
                yield found
        field_ids, main_view = self._fields
        for numbered in field_ids.numbers(main_view).values():
            if numbered.view.renderer is not None:  # built: its renderer is above
                continue
            view: object = numbered.view  # an `object`: see `_holds_upload`
            widget_id = f"cui-{numbered.number}-"
            found = None
            if isinstance(view, FilePathInputMixin):
                found = _saved_path(widget_id + FILE_PATH_INPUT_ROLE, view.path)
            elif isinstance(view, FileUploadMixin):
                found = _saved_files(widget_id + FILE_UPLOAD_ROLE, view)
            if found is not None:
                yield found

    def handle_event(
        self,
        widget_id: str,
        event: str,
        form: Mapping[str, str],
        *,
        studies_opened: int | None = None,
    ) -> Answer | None:
        """Apply a browser event to one of this session's widgets; None if it isn't one.

        Returns the fragments the event changed, with those changed outside any request
        since the last response, and the address of the page it navigated to, if it did
        (e.g. a toolbar link, or an app's own `navigate`).

        `studies_opened` is the session's as the post came: one that waited while a study opened
        is about the study before, and changes nothing (`_refuse_late`).
        """
        with self.lock:
            self._check_not_ended()
            if self._is_late(studies_opened):
                return self._refuse_late(widget_id)
            renderer = self._acting(widget_id, event)
            if renderer is None:
                return None
            work = renderer.work_before(event, form)
            if work is None:
                return self._respond(functools.partial(renderer.dispatch, event, form))
        act = work()
        with self.lock:
            # the session may have ended meanwhile, and what the page lets act may have changed
            self._check_not_ended()
            if self._is_late(studies_opened):
                return self._refuse_late(widget_id)
            is_there = self._acting(widget_id, event) is not None
            return self._respond(act) if is_there else None

    def _is_late(self, studies_opened: int | None) -> bool:
        return studies_opened is not None and studies_opened != self.studies_opened

    def _refuse_late(self, widget_id: str) -> Answer | None:
        """Leave the study just opened as it is, and show the widget again as it is there.

        Its new value could go unseen: the user acted on the study before, such as in another tab.
        """
        renderer = self._known(widget_id)
        if renderer is None:
            return None

        def tell() -> None:
            renderer.show_again()
            self._tell_late()

        return self._respond(tell)

    def _tell_late(self) -> None:
        message = self.main_view.tr("A study was opened: your last action was not done.")
        self.main_view.notify(message, LogType.WARNING)

    def show_again(self, widget_id: str, event: str) -> Answer | None:
        """Answer an `event` that the widget had already, whose answer the page lost."""
        with self.lock:
            self._check_not_ended()
            renderer = self._acting(widget_id, event)
            return None if renderer is None else self._respond(renderer.show_again)

    def pick_files(
        self,
        widget_id: str,
        files: Sequence[ReceivedFile],
        form: Mapping[str, str] | None = None,
        *,
        studies_opened: int | None = None,
    ) -> Answer | None:
        """Hand the files of one upload to their widget, as `pick_file` does for one file.

        Several files go to a `FileUploadView` with `multiple` only, which takes one file this
        way too: they go to one folder that the field holds, each under its own name
        (`_own_name`), and are refused together. Returns what `handle_event` does, and refuses
        those sent before a study opened (`studies_opened`) as it does.
        """
        with self.lock:
            self._check_not_ended()
            if self._is_late(studies_opened):
                return self._refuse_late(widget_id)
            # read only: `pick_file` checks that the page lets one file's widget act
            renderer = self._known(widget_id)
            takes_several = isinstance(renderer, WebFileUploadRenderer) and renderer.takes_several
            if not takes_several:
                if len(files) == 1:
                    file = files[0]
                    return self.pick_file(
                        widget_id, file.filename, file.path, form, file.media_type
                    )
                if renderer is None:
                    return None
                # a crafted post: the page sends one file to any other widget
                raise UnsupportedEventError(renderer, "file")
            assert isinstance(renderer, WebFileUploadRenderer)  # takes several
            self._acting(widget_id, "file")
            return self._keep_files(renderer, widget_id, files)

    def _keep_files(
        self, renderer: WebFileUploadRenderer, widget_id: str, files: Sequence[ReceivedFile]
    ) -> Answer:
        """Keep the files of one choice in a folder of their own, under their own names."""
        types = renderer.file_types
        first = files[0].filename
        for file in files:
            if types and _sent_suffix(file.filename) not in types:
                return self._refuse_file(file.filename, self._expected(types), len(files))
        names = [_own_name(file.filename) for file in files]
        keys = [_same_name_key(name) for name in names]
        if len(set(keys)) < len(keys):
            twice = next(file.filename for file, key in zip(files, keys) if keys.count(key) > 1)
            same_name = self.main_view.tr("another of the files chosen has the same name")
            return self._refuse_file(twice, same_name, len(files))
        directory = None
        try:
            directory = self._upload_directory(widget_id)
            for name, file in zip(names, files):
                shutil.move(str(file.path), str(directory / name))
        except OSError:
            # none of them: the field keeps the files it holds
            if directory is not None:
                shutil.rmtree(directory, ignore_errors=True)
            return self._refuse_file(first, self._no_room(len(files)), len(files))
        # only now: the field's previous files go once it holds these
        self._hold_upload(widget_id, directory, renderer.upload_view)
        uploaded = tuple(
            UploadedFile(
                _base_name(file.filename),
                (directory / name).stat().st_size,
                file.media_type,
                directory / name,
                is_temporary=True,
            )
            for name, file in zip(names, files)
        )
        return self._respond(functools.partial(renderer.pick_files, uploaded))

    def pick_file(
        self,
        widget_id: str,
        filename: str,
        received: Path,
        form: Mapping[str, str] | None = None,
        media_type: str = "",
    ) -> Answer | None:
        """Hand an uploaded file to a `PickFileAction`, a file field or a table's path cell.

        None if `widget_id` is none of them; a table's cell is the `form`'s row and column.
        `received` holds the file: it is moved, not copied, and stays if refused.
        The file then has its own name: for an action, gone once its callbacks have run. For
        a file field, kept until the session ends or the field's next upload, and then until
        the jobs are over (see `_remove_replaced_uploads`). For a cell, until the session ends
        or a table's upload finds no cell holding its path. With an `upload_folder`, the file
        is the app's, in that folder: removed only if, once the edit is over, no cell holds
        its path. One of a type they don't offer is refused in a notification. Returns what
        `handle_event` does.
        """
        suffix = _sent_suffix(filename)
        name = _upload_name(filename)
        with self.lock:
            # its body took a while, and nothing would remove what is kept after the session
            self._check_not_ended()
            try:
                renderer = self._acting(widget_id, "file")
            except UnsupportedEventError as refused:
                table = refused.renderer
                if not isinstance(table, WebTableRenderer):
                    raise
                # a stale page, such as of a table disabled since: the table as it now is
                return self._respond(functools.partial(table.pick_file, None, None))
            cell = None
            if isinstance(renderer, WebTableRenderer):
                cell = renderer.file_path_cell(form or {})
                if cell is None:  # a stale page: the table as it now is
                    return self._respond(functools.partial(renderer.pick_file, None, None))
                types = renderer.file_types(cell)
            elif isinstance(
                renderer, (WebActionRenderer, WebFilePathInputRenderer, WebFileUploadRenderer)
            ):
                types = renderer.file_types
            else:
                return None
            # before the move below replaces the file that the field holds
            if isinstance(renderer, WebFilePathInputRenderer) and not renderer.takes_upload:
                raise UnsupportedEventError(renderer, "file")
            if types and suffix not in types:
                return self._refuse_file(filename, self._expected(types))
            apply = self._applying_upload(renderer, cell, _base_name(filename), media_type)
            folder = self._upload_folder(renderer, cell)
            try:
                path = self._moved_upload(renderer, widget_id, name, received, folder)
            except OSError as error:  # not the app's callbacks' errors, about something else
                return self._refuse_file(
                    filename, self._no_room(1) if folder is None else self._write_error(error)
                )
            try:
                return self._respond(functools.partial(apply, path))
            finally:
                self._remove_unused_upload(renderer, folder, path)

    @staticmethod
    def _upload_folder(
        renderer: WebTableRenderer
        | WebActionRenderer
        | WebFilePathInputRenderer
        | WebFileUploadRenderer,
        cell: tuple[int, int] | None,
    ) -> Path | None:
        """Get the app's folder that keeps the upload of `renderer`, if it gives one."""
        if isinstance(renderer, WebTableRenderer):
            assert cell is not None  # a cell `file_path_cell` found
            return renderer.upload_folder(cell)
        if isinstance(renderer, WebFilePathInputRenderer):
            return renderer.upload_folder
        return None

    def _applying_upload(
        self,
        renderer: WebTableRenderer
        | WebActionRenderer
        | WebFilePathInputRenderer
        | WebFileUploadRenderer,
        cell: tuple[int, int] | None,
        name: str,
        media_type: str,
    ) -> Callable[[Path], None]:
        """Get what hands a kept upload, at its path, to `renderer`."""
        if isinstance(renderer, WebTableRenderer):
            return functools.partial(renderer.pick_file, cell)
        if isinstance(renderer, WebFileUploadRenderer):
            return functools.partial(self._hand_over, renderer, name, media_type)
        return renderer.pick_file

    def _moved_upload(
        self,
        renderer: WebTableRenderer
        | WebActionRenderer
        | WebFilePathInputRenderer
        | WebFileUploadRenderer,
        widget_id: str,
        name: str,
        received: Path,
        folder: Path | None,
    ) -> Path:
        """Move a received file where the session keeps it for `renderer`; get its path.

        In `folder`, the app's, if any.
        """
        if folder is not None:
            is_held = renderer.holds_file if isinstance(renderer, WebTableRenderer) else _no_path
            return _keep_in_folder(folder, name, received, is_held)
        if isinstance(renderer, WebActionRenderer):
            path = Path(tempfile.mkdtemp(prefix="composeui-", dir=scratch_directory()), name)
            shutil.move(str(received), str(path))
            return path
        if isinstance(renderer, WebTableRenderer):
            path = self._cell_upload_directory(widget_id, renderer.file_paths()) / name
            shutil.move(str(received), str(path))
            return path
        directory = self._upload_directory(widget_id)
        shutil.move(str(received), str(directory / name))
        # only now: a move that fails leaves the field with the file it holds
        view = renderer.upload_view if isinstance(renderer, WebFileUploadRenderer) else None
        self._hold_upload(widget_id, directory, view)
        return directory / name

    @staticmethod
    def _remove_unused_upload(
        renderer: WebTableRenderer
        | WebActionRenderer
        | WebFilePathInputRenderer
        | WebFileUploadRenderer,
        folder: Path | None,
        path: Path,
    ) -> None:
        """Remove an upload that its callbacks are done with."""
        # an action's file is gone once its callbacks have run
        if isinstance(renderer, WebActionRenderer):
            shutil.rmtree(path.parent, ignore_errors=True)
        # in the app's folder, e.g. the edit refused: the app has no use for it, and would
        # never remove it
        elif (
            folder is not None
            and isinstance(renderer, WebTableRenderer)
            and not renderer.holds_file(path)
        ):
            path.unlink(missing_ok=True)

    @staticmethod
    def _hand_over(renderer: WebFileUploadRenderer, name: str, media_type: str, path: Path) -> None:
        size = path.stat().st_size
        renderer.pick_file(UploadedFile(name, size, media_type, path, is_temporary=True))

    def refuse_upload(
        self, widget_id: str, filename: str, refusal: UploadRefusal, count: int = 1
    ) -> Answer | None:
        """Say why the files that arrived, `filename` the first of `count`, aren't kept.

        With a refusal of a folder dropped, such as `NO_FILE`, `filename` is the folder. None
        if the widget takes no file.
        """
        with self.lock:
            self._check_not_ended()
            renderer = self._acting(widget_id, "file")
            if not isinstance(
                renderer,
                (
                    WebTableRenderer,
                    WebActionRenderer,
                    WebFilePathInputRenderer,
                    WebFileUploadRenderer,
                ),
            ):
                return None
            return self._refuse_file(filename, self._refusal_error(renderer, refusal, count), count)

    def _refusal_error(
        self,
        renderer: WebTableRenderer
        | WebActionRenderer
        | WebFilePathInputRenderer
        | WebFileUploadRenderer,
        refusal: UploadRefusal,
        count: int,
    ) -> str:
        """Get why the files of a refused upload, `count` of them, aren't kept."""
        tr = self.main_view.tr
        # the types a folder's files were read for, if any: ".shp or .dbf"
        types = renderer.file_types if isinstance(renderer, WebFileUploadRenderer) else []
        errors = {
            UploadRefusal.NO_ROOM: self._no_room(count),
            UploadRefusal.TOO_MANY: tr("at most {count} files go at once"),
            UploadRefusal.TOO_LARGE: (
                tr("the files are larger than {size} MiB together")
                if count > 1
                else tr("the file is larger than {size} MiB")
            ),
            UploadRefusal.ONE_FILE: tr("one file goes there at a time"),
            UploadRefusal.NO_FILE: (
                tr("the folder holds no {types} file") if types else tr("the folder holds no file")
            ),
            UploadRefusal.LARGE_FOLDER: tr(
                "the folder holds more than {entries} files and folders to read"
            ),
            UploadRefusal.FOLDER_TOO_MANY: (
                tr("the folder holds more than {count} {types} files")
                if types
                else tr("the folder holds more than {count} files")
            ),
            UploadRefusal.FOLDER_TOO_LARGE: (
                tr("the folder's {types} files are larger than {size} MiB together")
                if types
                else tr("the folder's files are larger than {size} MiB together")
            ),
        }
        return errors[refusal].format(
            count=MAX_UPLOAD_FILES,
            entries=MAX_DROP_ENTRIES,
            size=f"{self.settings.max_upload_size / 1024**2:g}",
            types=self._or(types),
        )

    def _or(self, types: Sequence[str]) -> str:
        """Join file types as a choice, in the main view's language: ".md or .markdown"."""
        return join_text(self.main_view.tr(" or "), types)

    def _expected(self, types: Sequence[str]) -> str:
        """Say that only a file of `types` goes there."""
        return self.main_view.tr("expected a {types} file").format(types=self._or(types))

    def _no_room(self, count: int) -> str:
        """Say that the disk has no room for the `count` files of one upload."""
        if count == 1:
            return self.main_view.tr("the server has no room for it right now")
        return self.main_view.tr("the server has no room for them right now")

    def _write_error(self, error: OSError) -> str:
        """Say why a file can't be written, e.g. "permission denied", without naming its path.

        The system's own reason is in the server's language, not the app's.
        """
        unknown = self.main_view.tr("the file can't be written")
        return error.strerror.lower() if error.strerror else unknown

    def _refuse_file(self, filename: str, error: str, count: int = 1) -> Answer:
        tr = self.main_view.tr
        messages = {
            1: tr("Can't open {name}: {error}."),
            2: tr("Can't open {name} and 1 other file: {error}."),
        }
        message = messages.get(count, tr("Can't open {name} and {count} other files: {error}."))
        message = message.format(name=repr(filename), error=error, count=count - 1)
        return self._respond(functools.partial(self.main_view.notify, message, LogType.ERROR))

    def _uploads_parent(self) -> Path:
        """Get the folder of the session's uploads: the server's, else the process's own."""
        if self._uploads_folder is None:
            return scratch_directory()
        self._uploads_folder.mkdir(mode=0o700, exist_ok=True)
        return self._uploads_folder

    def _upload_directory(self, widget_id: str) -> Path:
        """Get a new directory for a field's upload, which `_hold_upload` makes the field's."""
        if self._uploads is None:
            self._uploads = Path(tempfile.mkdtemp(prefix="composeui-", dir=self._uploads_parent()))
        field = self._uploads / widget_id
        field.mkdir(exist_ok=True)
        return Path(tempfile.mkdtemp(dir=field))

    def _hold_upload(self, widget_id: str, directory: Path, view: _UserFiles | None) -> None:
        """Make `directory` the field's upload, once its file is there: the last one is replaced.

        The upload `view`'s, if it's one: else a path field's.
        """
        if widget_id in self._held_uploads:
            self._replaced_uploads.append(self._held_uploads[widget_id].directory)
        self._held_uploads[widget_id] = _held(directory, view)

    def _remove_replaced_uploads(self) -> None:
        """Remove the uploads replaced or cleared, once no job is running.

        A job may read a replaced file, and may not have opened it yet: nothing says which
        file a job reads, so any job running keeps them all. A request brings this here: while
        jobs run, the page's poller does.
        """
        # through the view: a field on a page not built yet has no renderer
        for widget_id, held in list(self._held_uploads.items()):
            # a list's record that the list removed keeps its upload until the session ends,
            # which the app may still read: the app deletes its own files
            if held.is_let_go() and (widget_id in self.renderers or not _is_counted(widget_id)):
                self._replaced_uploads.append(self._held_uploads.pop(widget_id).directory)
        if not self.main_view.jobs.has_workers and len(self._replaced_uploads) > 0:
            # else another view shows its files, e.g. one that the app gave them to, or a
            # path copied in the app's code: they stay until the session ends
            shown = self._shown_folders(self._replaced_uploads)
            for directory in self._replaced_uploads:
                if directory not in shown:
                    shutil.rmtree(directory, ignore_errors=True)
            self._replaced_uploads.clear()

    def _shown_folders(self, folders: Iterable[Path]) -> set[Path]:
        """Get those of `folders` whose files or paths the session's views show.

        Of upload views, path fields, outside `server_roots` too, and a table's path cells: a
        source's table has none. A walk of every view, and of each cell of a table: only as
        an upload is removed.
        """
        seen = _ShownFolders(folders)
        for found in _views(self.main_view):
            view: object = found  # an `object`: see `_holds_upload`
            if isinstance(view, FileUploadMixin):
                for file in view.files:
                    seen.see(file.path)
            elif isinstance(view, PathInputMixin):
                seen.see(view._typed_path())  # noqa: SLF001 (the path typed, outside the roots too)
            elif isinstance(view, TableMixin):
                seen.see_cells(view)
        return seen.shown

    def _cell_upload_directory(self, widget_id: str, kept: set[str]) -> Path:
        """Get a new directory for a table cell's upload, among the table's.

        The cells' rows move, and one cell's path may be copied to another: each upload has
        its own directory, removed once no path of `kept` is in it, nor of another view. Only
        those that this session made: one of an earlier session may be another table's
        (`_cell_uploads`), and stays until the session closes.
        """
        if self._uploads is None:
            self._uploads = Path(tempfile.mkdtemp(prefix="composeui-", dir=self._uploads_parent()))
        table = self._uploads / widget_id
        table.mkdir(exist_ok=True)
        left = [
            directory
            for directory in table.iterdir()
            if directory in self._cell_uploads
            and not any(str(path) in kept for path in directory.iterdir())
        ]
        # else another view shows it, e.g. a field where the app copied the path: it stays
        # until no view does, at a later upload of the table
        shown = self._shown_folders(left) if len(left) > 0 else set()
        for directory in left:
            if directory not in shown:
                shutil.rmtree(directory)
                self._cell_uploads.discard(directory)
        made = Path(tempfile.mkdtemp(dir=table))
        self._cell_uploads.add(made)
        return made

    def _apply(self, apply: Callable[[], None]) -> None:
        """Run `apply` against the tree, with the other sessions' changes that it reads."""
        # before the event's batch: the other sessions' changes aren't the user's
        # (`Jobs._catch_up`)
        self._catch_up()
        # the reactive methods run once for all of the event's changes
        with batch(), contextlib.suppress(GivenBackError):  # refused: the answer shows it
            apply()
        # e.g. New: once the reactive methods have run too
        if self._is_loaded_again:
            self._note_loaded_sources()
        self._remove_replaced_uploads()

    def _respond(self, apply: Callable[[], None]) -> Answer:
        """Run `apply` against the tree and return what changed, as `handle_event` does."""
        with self.lock, collect_dirty() as dirty:
            try:
                self._apply(apply)
            except Exception:  # the next answer brings what it changed before the error
                self.pending.update(dirty)
                raise
            return self._answer(dirty)

    def _settle_pages(self) -> None:
        """Free the pages that the user left for enough others, as an answer goes out.

        Not while another request waits outside the lock, such as an upload arriving: it may
        name a widget of one. A later answer frees them then.
        """
        kept_pages = None if self._is_held_by_another else self._kept_pages
        for router in list(self.routers):
            if kept_pages is not None:
                router.free_left_pages(kept_pages)
            router.note_answered()

    def _answer(self, dirty: dict[str, WebRenderer[Any]]) -> Answer:
        """Render what changed since the page showed it, as `handle_event` returns it."""
        self._settle_pages()
        # after: the event may hand changes over with `call_on_main_thread` too
        body, sent = self._render_changes(dirty)
        body += self._changed_parts()
        body += self._downloads_marker()
        # a new page goes in the browser's history
        return self._numbered(body, sent)

    def _render_changes(
        self,
        dirty: Mapping[str, WebRenderer[Any]],
        shown: str | None = None,
        *,
        is_poll: bool = False,
    ) -> tuple[Markup, SentChanges]:
        """Render `dirty`, what changed outside any request, and what the page lost.

        Leaves out the widget of id `shown`, which the answer holds already. Returns what the
        answer brings too, that widget included.

        When the drawing of a widget raises, so does this, and the next answer brings the changes.
        That one goes out without a widget that raises again, and tells the user. Each answer to
        the user tries it again then, but not a poll (`is_poll`), unless it changed.
        """
        lost, gone, leaves_to = self._take_lost()
        gone |= self._undeleted
        changed = {**lost, **self.take_pending(), **dirty}
        waiting = {n: r for n, r in self._undrawn.items() if n not in changed}
        left = {n: r for n, r in waiting.items() if is_poll and n in self._told_undrawn}
        changed.update((n, r) for n, r in waiting.items() if n not in left)
        # before the render, which clears the parts
        widgets = {name: _parts_to_send(renderer) for name, renderer in changed.items()}
        drawn_apart = {name for name, renderer in changed.items() if renderer.is_drawn_apart}
        # e.g. the dialog of a record gone: its delete goes out once
        deleted = {name for name in drawn_apart if name not in self.renderers}
        if shown is not None:
            widgets[shown] = {}
        own = {name: changed.pop(name) for name in (shown,) if name is not None and name in changed}
        removed = Markup("").join(
            Html('<div id="{}" hx-swap-oob="delete"></div>').format(name) for name in gone
        )
        widgets.update((name, {}) for name in gone)
        undrawn: set[str] = set()

        def leaves_out(name: str) -> bool:
            undrawn.add(name)
            if name not in self._undrawn:
                LOGGER.exception("%s %s can't be drawn", changed[name].role, name)
            return name in self._undrawn

        # the notice of a database that refuses a table's rows: lost, it comes again with the table
        tell_outdated = self.main_view._tell_outdated  # noqa: SLF001 (its backend)
        try:
            body = removed + render_dirty(
                changed, tell_outdated=tell_outdated, leaves_out=leaves_out
            )
        except Exception:
            self._undeleted |= deleted
            changed.update(own)  # drawn already, but its answer doesn't go out
            self._undrawn = {**left, **self._keep_for_next(changed, widgets, undrawn)}
            raise
        self._undeleted.clear()
        self._undrawn = left
        if len(undrawn) > 0:
            failed = {name: changed[name] for name in undrawn}
            self._undrawn = {**left, **self._keep_for_next(failed, widgets, undrawn)}
            for name in undrawn:
                del widgets[name]  # not in this answer
            body += self._tell_undrawn(undrawn, widgets)
        self._told_undrawn &= self._undrawn.keys()
        return body, SentChanges(widgets, frozenset(drawn_apart | gone), leaves_to=leaves_to)

    def _keep_for_next(
        self,
        changed: Mapping[str, WebRenderer[Any]],
        parts: Mapping[str, Mapping[str, Any]],
        undrawn: set[str],
    ) -> dict[str, WebRenderer[Any]]:
        """Have the next answer bring the widgets of `changed`, of which this one drew `parts`.

        Returns those of `undrawn`, which the caller keeps apart.
        """
        with collect_dirty() as waiting:
            for name, renderer in changed.items():
                renderer.show_again(parts[name])
        self.pending.update((n, r) for n, r in waiting.items() if n not in undrawn)
        return {name: changed[name] for name in undrawn}

    def _tell_undrawn(self, undrawn: set[str], widgets: dict[str, Mapping[str, Any]]) -> Markup:
        """Tell the user that the page keeps old values, once for each widget of `undrawn`.

        Adds to `widgets` what the notice changes.
        """
        if undrawn <= self._told_undrawn:
            return Markup()
        self._told_undrawn |= undrawn
        with collect_dirty() as told:
            message = self.main_view.tr(
                "Part of the page can't be updated: it shows its previous values."
            )
            self.main_view.notify(message, LogType.ERROR)
        widgets.update((name, renderer.changed_parts()) for name, renderer in told.items())
        return render_dirty(told)

    def _take_lost(self) -> tuple[dict[str, WebRenderer[Any]], set[str], str | None]:
        """Get the widgets that the page's lost answers brought, to send as they now are.

        Gets the ids of the dialogs gone since too, to remove: nothing else removes a widget drawn
        at the end of the page. And where a lost answer sent the page, which leaves again with this
        one. A widget changed again meanwhile goes out once.
        """
        page, report = _ANSWERED_PAGE.get(), _ANSWER_REPORT.get()
        if page is None or report is None:
            return {}, set(), None
        answers = self._answer_order.lost(page, report)
        if answers is None:
            # each view that no other one draws: these bring the others
            answers = [
                SentChanges(
                    {
                        name: {}
                        for name, renderer in self.renderers.items()
                        if renderer.parent is None or renderer.is_drawn_apart
                    }
                )
            ]
        elif len(answers) == 0:
            return {}, set(), None
        self._page_parts = None
        if self._answer_order.lost_address(page, report):
            self._address = None
            self._adds_entry = self._adds_entry or any(sent.replaces is False for sent in answers)
        gone: set[str] = set()
        with collect_dirty() as lost:
            for sent in answers:
                for widget_id, parts in sent.widgets.items():
                    renderer = self._widget(widget_id)
                    if renderer is not None:
                        renderer.show_again(parts)
                    elif widget_id in sent.drawn_apart:
                        gone.add(widget_id)
        leaves_to = next((sent.leaves_to for sent in answers if sent.leaves_to is not None), None)
        return lost, gone, leaves_to

    def _numbered(self, body: str, sent: SentChanges) -> Answer:
        """Make the next answer to its page of `body`, under the lock that rendered it.

        It brings `sent`.
        """
        page = _ANSWERED_PAGE.get()
        moved = self._moved_to()
        # under the same lock as the event: another tab's answer would else take it
        leaves_to = self.take_log_out() or sent.leaves_to or ("/" if self.closed else None)
        number = None
        if page is not None:
            replaces = None if moved is None else moved.change is not AddressChange.NEW_ENTRY
            sent = attrs.evolve(sent, replaces=replaces, leaves_to=leaves_to)
            number = self._answer_order.number(page, sent, _ANSWER_REPORT.get())
        # e.g. Exit, or a job's callback: this answer drops the session, once the lock is free. A
        # request that waits for the lock now comes too late
        if leaves_to is not None and self.closed and not self.is_leaving:
            # the page first: another tab's request may drop the session once it leaves
            self.departure = None if page is None else Departure(page, leaves_to)
            self.is_leaving = True
        return Answer(body, moved, number, leaves_to)

    def _parts(self) -> _PageParts:
        """Get the language, titles and jobs' poller as the page shows them once sent."""
        main_view = self.main_view
        return _PageParts(
            language=main_view.language,
            title=main_view.title,
            tab_title=window_title(main_view.app_status, main_view.title),
            poller=jobs_poller(main_view.jobs),
        )

    def _changed_parts(self, *, poller: bool = True) -> Markup:
        """Render the parts of the page that changed since it got them, and take them as sent.

        The language and the titles change the brand, the page's marker and the menus' texts.
        With `poller`, the jobs' poller too, if it changed: a poll's answer is the poller.
        """
        main_view = self.main_view
        renderer = main_view.renderer
        assert isinstance(renderer, WebMainRenderer)  # the session rendered it on the web
        shown, parts = self._page_parts, self._parts()
        self._page_parts = parts
        body = Markup()
        if shown is None or parts.title != shown.title:
            body += renderer.brand_html(oob=True)
        if shown is None or (parts.language, parts.tab_title) != (shown.language, shown.tab_title):
            body += page_marker(parts.language, parts.tab_title, oob=True)
        if shown is None or parts.language != shown.language:
            body += renderer.user_menu_html(oob=True)  # its Log out's text
            body += theme_menu_html(main_view.tr, oob=True)
            body += connection_notice(main_view.tr, oob=True)
            body += file_progress(main_view.tr, oob=True)
        if poller and (shown is None or parts.poller != shown.poller):
            body += jobs_poller(main_view.jobs, oob=True)
        return body

    def save_state(self) -> tuple[str, bytes, str]:
        """Return a download name, the saved study (`save_study`'s) and its media type.

        For a link's GET, which only downloads, and changes nothing.
        """
        study, _warning = self._study_file(is_save=False)
        return study

    def _study_file(self, *, is_save: bool) -> tuple[tuple[str, bytes, str], str | None]:
        """Get what `save_state` returns, and a warning if Open would refuse the study, else None.

        With `is_save`, the user saved the study (Save's post): it has no unsaved changes
        any more, unless Open would refuse it.
        """
        with (
            self.lock,
            tempfile.TemporaryDirectory(prefix="composeui-", dir=scratch_directory()) as directory,
        ):
            self._check_not_ended()
            main_view = self.main_view
            if main_view.state_filepath is not None:
                name = main_view.state_filepath.name
            else:
                name = f"{main_view.title.lower()}{main_view.extension}"
            state_filepath = main_view.state_filepath
            saved_study = main_view._saved_study  # noqa: SLF001 (kept unless saved)
            path = Path(directory, "study")
            save_study(main_view, self.model, path)
            # the browser's file is wherever it saves the download, not this scratch one
            main_view.state_filepath = state_filepath
            name = safe_filename(name)
            warning = self._too_large_to_open(path, name) if is_save else None
            if not is_save or warning is not None:
                main_view._saved_study = saved_study  # noqa: SLF001 (the main view's study, which only the core and backends keep)
            media_type = "application/zip" if has_data(self.model) else "application/json"
            return (name, path.read_bytes(), media_type), warning

    def _too_large_to_open(self, path: Path, name: str) -> str | None:
        """Get the warning that Open would refuse the study in `path` for its size, or None.

        `name` is the file's name for the user.
        """
        limit = study_limit(self.settings)
        if limit is None:
            return None
        tr = self.main_view.tr
        size = path.stat().st_size
        if size > limit:
            message = tr(
                "{name} is downloaded, but this app can't open it again: it takes {size} MiB, and"
                " the limit is {limit} MiB. The study doesn't count as saved."
            )
        else:
            limit *= _UNPACKED_TIMES
            size = unpacked_size(path)
            if size <= limit:
                return None
            message = tr(
                "{name} is downloaded, but this app can't open it again: its data takes {size} MiB"
                " once unpacked, and the limit is {limit} MiB. The study doesn't count as saved."
            )
        # rounded up: a size just over the limit never reads as the limit
        shown = math.ceil(size / 1024**2 * 10) / 10
        return message.format(name=repr(name), size=f"{shown:g}", limit=f"{limit / 1024**2:g}")

    def load_state(
        self, trigger: str | None, filename: str, received: Path | UploadRefusal
    ) -> Answer:
        """Fire Open's own `triggered`, then load an uploaded state file.

        `received` is the path of the file, which the session moves to keep it, or why the file
        wasn't kept: too large, or a full disk. Returns what `handle_event` does: the views that the
        study and the action changed, without a reload of the page. On failure, a notification says
        why. A study with unsaved changes, or a run that asks, is replaced once the user agrees
        (`MainView.ask_discard_changes`): the fragments show the question, and its answer, a post of
        its own, loads the file. The file is uploaded first, as the browser's picker sends it at
        once; one of another type, or too large, is refused before the question.
        """
        with self.lock:
            self._check_not_ended()
            # first: a refusal changes nothing
            action = self._study_action(trigger, saves=False)

            def apply() -> None:
                action.dispatch("triggered", {})
                self._load_upload(filename, received)

            with collect_dirty() as dirty:
                self._apply(apply)
                return self._answer(dirty)

    def _load_upload(self, filename: str, received: Path | UploadRefusal) -> None:
        """Open an uploaded study, ask first, or refuse it, as `load_state` says."""
        main_view = self.main_view
        extension = main_view.extension
        if Path(filename).suffix != extension:
            self._refuse_upload(filename, self._expected([extension]))
        elif received is UploadRefusal.NO_ROOM:
            self._refuse_upload(filename, self._no_room(1))
        elif isinstance(received, UploadRefusal):
            error = main_view.tr("the file is larger than {size} MiB")
            size = f"{self.settings.max_study_size / 1024**2:g}"
            self._refuse_upload(filename, error.format(size=size))
        else:
            try:
                directory = Path(tempfile.mkdtemp(prefix="composeui-", dir=scratch_directory()))
                # The file belongs to the call that opens it, which waits for the answer if the
                # study asks. Nothing tells that a question was canceled or replaced: its dialog
                # lets go of the call, and the file goes with it. A session asking doesn't
                # hibernate (`can_hibernate`), so the file never needs saving.
                open_study = functools.partial(self._open_upload, filename, directory)
                remove = weakref.finalize(open_study, shutil.rmtree, directory, ignore_errors=True)
                shutil.move(str(received), str(directory / _STUDY_NAME))
                # only now: a move that fails leaves the question about another study
                self._remove_study = remove
            except OSError:
                self._refuse_upload(filename, self._no_room(1))
                return
            main_view.ask_discard_changes(open_study)

    def _open_upload(self, filename: str, directory: Path) -> None:
        """Open the study uploaded to `directory`, or say in a notification why it can't."""
        limit = study_limit(self.settings)
        path = directory / _STUDY_NAME
        try:
            # its data goes to the disk too, up to 20 times the file's size limit
            free = shutil.disk_usage(directory).free - unpacked_size(path)
            if free < study_free_disk(self.settings):
                self._refuse_upload(filename, self._no_room(1))
                return
            with noting_opened() as opened:
                try:
                    open_named_study(
                        self.main_view,
                        self.model,
                        path,
                        Path(filename).name,
                        max_size=None if limit is None else _UNPACKED_TIMES * limit,
                    )
                except InvalidStateError as error:
                    self._refuse_upload(filename, str(error))
                finally:
                    # open, also when `loaded` raised: the user's file, not our copy, unless
                    # a callback of `loaded` put another study in its place
                    if opened:
                        self.studies_opened += 1
                        if self.main_view.state_filepath == path:
                            self.main_view.state_filepath = Path(Path(filename).name)
                        self._note_loaded_sources()
        finally:
            # now: an error's traceback would keep the call, and the file with it
            shutil.rmtree(directory, ignore_errors=True)

    def _refuse_upload(self, filename: str, error: str) -> None:
        message = self.main_view.tr("Can't open {name}: {error}.")
        self.main_view.notify(message.format(name=repr(filename), error=error), LogType.ERROR)

    def fragment(self, widget_id: str) -> Answer | None:
        """Render one of this session's widgets as it is now; None if it isn't one.

        What changed outside any request comes along too, as with `poll_jobs`, with the
        address of the page that it navigated to, and what the page lost.
        """
        with self.lock:
            self._check_not_ended()
            renderer = self._known(widget_id)
            if renderer is None:
                return None
            html = renderer.to_html()  # first: if it can't read its rows, the others stay pending
            changes, sent = self._render_changes({}, shown=widget_id)
            body = html + changes + self._changed_parts()
            self._settle_pages()  # only now: the widget's page may be one to free
            return self._numbered(body + self._downloads_marker(), sent)

    def chart_image(
        self, widget_id: str, image_format: str, query: Mapping[str, str]
    ) -> tuple[str, bytes] | None:
        """Draw the image of one of this session's charts or heatmaps; None if it isn't one.

        Raises `ValueError` for a format or a range it can't draw.
        """
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(
                renderer, (WebChartRenderer, WebPieChartRenderer, WebHeatmapRenderer)
            ):
                return None
            return renderer.image(image_format, query)

    def picture(self, widget_id: str, version: str) -> tuple[bytes, str] | None:
        """Get the content and media type of one of this session's images; None if not one."""
        with self.lock:
            renderer = self._widget(widget_id)
        if not isinstance(renderer, WebImageRenderer):
            return None
        # outside the lock: a file can take a while to read, and the session's requests go on
        return renderer.picture(version)

    def mesh_geometry(self, widget_id: str, version: str) -> bytes | None:
        """Get the geometry of one of this session's mesh views at `version`; None if not one.

        Raises `OutdatedMeshError` when the view shows another version.
        """
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(renderer, WebMeshRenderer):
                return None
            make = renderer.geometry(version)
        # outside the lock: a large mesh's surfaces take a while, and the session's requests go on
        return make()

    def mesh_field(self, widget_id: str, version: str) -> bytes | None:
        """Get the field of one of this session's mesh views at `version`; None if not one.

        Raises `OutdatedMeshError` when the view shows another version.
        """
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(renderer, WebMeshRenderer):
                return None
            make = renderer.field(version)
        # outside the lock, as the geometry: it may make the surfaces first
        return make()

    def mesh_deformation(self, widget_id: str, version: str) -> bytes | None:
        """Get the deformation of one of this session's mesh views at `version`; None if not one.

        Raises `OutdatedMeshError` when the view shows another version.
        """
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(renderer, WebMeshRenderer):
                return None
            make = renderer.deformation(version)
        # outside the lock, as the geometry: it may make the surfaces first
        return make()

    def mesh_text(self, widget_id: str, query: Mapping[str, str]) -> str | None:
        """Get the text of a place of one of this session's mesh views; None if not one.

        Raises `OutdatedMeshError` when the view shows another image than `query` names, and
        `UnknownPlaceError` for a place that the image lacks.
        """
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(renderer, WebMeshRenderer):
                return None
            make = renderer.hover_text(query)
        # outside the lock, as the geometry: it may make the surfaces first
        return make()

    def console_text(self, widget_id: str) -> tuple[str, str] | None:
        """Get the file name and the text of one of this session's consoles; None if not one."""
        with self.lock:
            renderer = self._widget(widget_id)
            if not isinstance(renderer, WebConsoleRenderer):
                return None
            return renderer.text_file()

    def table_csv(self, widget_id: str) -> tuple[str, Iterator[str]] | None:
        """Get the file name and the CSV, in pieces, of one of this session's large tables.

        None if it isn't one, or if it doesn't export (`export_filename` None).

        The rows shown at the call (`SourceTableView.csv_chunks`), each piece read under the
        session's lock: the session's other requests go on between two pieces.
        """
        with self.lock:
            renderer = self._large_table(widget_id)
            csv_file = None if renderer is None else renderer.csv_file()
            if csv_file is None:
                return None
            filename, chunks = csv_file
            return filename, self._read_in_pieces(chunks)

    def table_selection(self, widget_id: str) -> Iterator[str] | None:
        """Get the text that a copy of a large table's selected rows takes, in pieces.

        None if it isn't one of this session's. As `table_csv` reads them.
        """
        with self.lock:
            renderer = self._large_table(widget_id)
            return None if renderer is None else self._read_in_pieces(renderer.copied_chunks())

    def _large_table(self, widget_id: str) -> WebSourceTableRenderer | None:
        """Get a large table to read; None for another widget, or once the session ended."""
        renderer = self._widget(widget_id)
        # an ended session's source may read a closed database
        if self.is_over or not isinstance(renderer, WebSourceTableRenderer):
            return None
        return renderer

    def _read_in_pieces(self, chunks: Iterator[str]) -> Iterator[str]:
        """Read `chunks` under the session's lock, taken for each piece; the caller holds it."""
        # the headers and the first rows now: a source that refuses to be read, such as an
        # upgraded database, still gets an answer that says so
        chunks = itertools.chain(list(itertools.islice(chunks, 2)), chunks)

        def locked() -> Iterator[str]:
            # the source must stay open until the last row. Not `held`: each piece runs apart
            # from the request's context
            with self._counted():
                while True:
                    with self.lock:
                        # several: each piece sent costs a change of thread
                        piece = list(itertools.islice(chunks, _SENT_CHUNKS))
                    if len(piece) == 0:
                        return
                    yield "".join(piece)

        return locked()

    def poll_jobs(self, missed: Collection[str] = ()) -> Answer:
        """Render the jobs' poller, what changed outside any request, and what the page lost.

        Render also the widgets with the ids `missed`, as they are: the browser changed them, such
        as a dialog that it closed, for a post that never came.

        The poller fetches this while the main view's jobs run (see `jobs_poller`). Along
        with the address of the page that a change navigated to, as `handle_event` does
        (e.g. a job's `finished` callback).
        """
        with self.lock:
            self._check_not_ended()
            with collect_dirty() as dirty:
                self._catch_up()
                for widget_id in missed:
                    renderer = self._widget(widget_id)
                    if renderer is not None:
                        renderer.show_again()
            self._settle_pages()
            pending, sent = self._render_changes(dirty, is_poll=True)
            self._remove_replaced_uploads()
            # e.g. the language that a job's callback or Save's action changed: the page asks
            # once Save's file came
            pending += self._changed_parts(poller=False)
            downloads = self._downloads_marker()
            poller = jobs_poller(self.main_view.jobs)
            return self._numbered(poller + pending + downloads, sent)

    def _catch_up(self) -> None:
        """Emit the other sessions' changes since the last request, e.g. a shared database's.

        Here, on the session's request: a write in another session calls no code of this one.
        """
        self.main_view.jobs._catch_up()  # noqa: SLF001 (the session takes them at its requests)

    def tell_outdated(self) -> Answer:
        """Tell the user of a `DatabaseVersionError` that the app didn't catch."""
        with self.lock:
            self._check_not_ended()
            return self._respond(self.main_view._tell_outdated)  # noqa: SLF001 (its backend)

    def follow(self, missed: Collection[str] = ()) -> tuple[Answer, bool]:
        """Render what `poll_jobs` does, for a poller that only follows other sessions.

        Along with whether the fetch counts as the user's (`MainView.keeps_live`).
        """
        with self.lock:
            return self.poll_jobs(missed), self.main_view.keeps_live()

    def needs_stream(self) -> tuple[bool, bool]:
        """Tell whether an open page still needs its stream, and whether it uses the session.

        As its asks would: those for the jobs count as the user's, those for the other sessions'
        changes only if `MainView.keeps_live`. It never waits for the session: one at work needs
        its stream, and the next look counts the use.
        """
        if not self.lock.acquire(blocking=False):
            return True, False
        try:
            jobs = self.main_view.jobs
            if self.has_ended or not (jobs.is_running or jobs.follows_others):
                return False, False
            return True, not follows_only(jobs) or self.main_view.keeps_live()
        finally:
            self.lock.release()

    @property
    def _downloads(self) -> Downloads:
        renderer = self.main_view.renderer
        assert isinstance(renderer, WebMainRenderer)  # the session rendered it on the web
        return renderer.downloads

    def _downloads_marker(self) -> str:
        """Name the files the page hasn't fetched yet, swapped in its own; none without any."""
        tickets = self._downloads.tickets()
        return downloads_marker(tickets, oob=True, url=self.url) if tickets else ""

    def take_download(self, ticket: str, *, claim: bool = True) -> DownloadedFile | None:
        """Get the file of one of this session's tickets; None if it has none.

        A `StreamContent` once, by the fetch that `claim`s it (see `Downloads.take`).
        """
        with self.lock:
            return self._downloads.take(ticket, claim=claim)

    def take_url(self, ticket: str) -> OpenedUrl | None:
        """Get the URL of one of this session's tickets, which `open_url` gave; None if none."""
        with self.lock:
            return self._downloads.take_url(ticket)


#: a session id, as `SessionStore.get_or_create` makes them: also its saved directory's name
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]{43}")
#: shortest time in seconds between two checks of every session's expiry, or `ttl` if shorter:
#: the next check comes with the first request after it
_MAX_EXPIRY_INTERVAL = 1.0
#: shortest time in seconds that `SessionStore.left_for` knows where a page went: a page on its
#: way to a slow one must not reload
_LEAVING_TIME = 60.0
#: how many pages `SessionStore.left_for` knows at most, but for those that left within
#: `_LEAVING_TIME`: the oldest are forgotten first
_MAX_LEFT_PAGES = 10_000


def _release_after_workers(lock: FolderLock, sessions: list[WebSession]) -> None:
    """Release `lock` once the job threads of every one of `sessions` have ended: now if none.

    Their uploads are removed then (`WebSession.close`), in the folder that `lock` holds.
    """
    remaining = len(sessions) + 1
    counted = threading.Lock()

    def one_done() -> None:
        nonlocal remaining
        with counted:
            remaining -= 1
            last = remaining == 0
        if last:
            lock.release()

    for session in sessions:
        session.main_view.jobs.after_workers(one_done)
    one_done()


def _is_session_name(name: str, suffix: str) -> bool:
    """Tell whether `name` is a session's id followed by `suffix`, as the store names them."""
    return name.endswith(suffix) and _SESSION_ID.fullmatch(name[: -len(suffix)]) is not None


def _remove_saved(directory: Path, uploads_folder: Path | None) -> None:
    """Remove a session saved in `directory`, with the uploads it names, if they're ours."""
    uploads = _saved_uploads(directory / _UPLOADS_NAME, uploads_folder)
    if uploads is not None:
        shutil.rmtree(uploads, ignore_errors=True)
    shutil.rmtree(directory, ignore_errors=True)


class Hibernation(NamedTuple):
    """When idle sessions go to disk (`WebSettings.session_idle`)."""

    #: seconds a session is idle before it's saved and freed
    idle: float
    #: most sessions on disk at once: past it, the idle ones stay in memory
    max_saved: int


class SessionFolder(NamedTuple):
    """Where the sessions outlive the server (`WebSettings.session_folder`)."""

    path: Path
    #: most sessions on disk at once: past it, the server's stop saves no more
    max_saved: int


class _Place(enum.Enum):
    """Where a session is: in memory, or on disk, or between the two."""

    LIVE = enum.auto()
    SAVING = enum.auto()
    ON_DISK = enum.auto()
    WAKING = enum.auto()


class _Entry:
    """A session of the store, wherever it is."""

    __slots__ = (
        "browser",
        "claimed",
        "last_seen",
        "place",
        "session",
        "settled",
        "touched",
        "unsaveable",
        "user",
    )

    def __init__(
        self,
        session: WebSession | None,
        place: _Place,
        user: str | None,
        browser: str | None = None,
    ) -> None:
        self.place = place
        #: the id of the user it belongs to (`User.id`): no other user's request gets it
        self.user = user
        #: the id of the browser it belongs to, with a session per tab (`per_tab`): its id
        #: is in the tab's address, which another browser's request may name too
        self.browser = browser
        #: its browser came back for it: with `per_tab`, a new session goes to the address
        #: of its tab, whose request a client without the cookie makes without its browser
        self.claimed = True
        #: None while on disk
        self.session = session
        self.last_seen = time.monotonic()
        #: set once the session is saved or woken: the requests that came meanwhile wait
        self.settled: threading.Event | None = None
        #: a request came while it was being saved: it stays in memory
        self.touched = False
        #: saving it failed: it stays in memory, never tried again
        self.unsaveable = False

    def idle_since(self) -> float:
        """Get when its last request came, or ended if it held the session (`held`)."""
        assert self.session is not None  # in memory: only those are idle
        return max(self.last_seen, self.session.held_until)

    def is_expired(self, now: float, ttl: float) -> bool:
        """Tell whether it was idle for `ttl` seconds at `now`; never while saved or woken."""
        if self.place is _Place.ON_DISK:
            return now - self.last_seen >= ttl
        if self.place is not _Place.LIVE:
            return False
        assert self.session is not None  # in memory
        return not self.session.is_held and now - self.idle_since() >= ttl


class SessionStore:
    """The sessions by id, each dropped once idle for longer than `ttl` seconds.

    Expiry is checked as the store is used: each request checks its own session, and every
    session at most once a second, or when the store is full and one may have expired. So an
    idle server keeps its sessions until the next request.
    A dropped session's `StatusBar` timer may still fire; it then clears a message on a tree
    nothing displays any more, which is harmless.

    With `hibernation`, `hibernate_idle` saves each session idle for its `idle` seconds to
    a directory of its own, if it `can_hibernate`, and frees it. Its next request builds
    the session again and opens what was saved: its page then reloads, as the session that
    served it is gone. At most its `max_saved` sessions are on disk; past it, they stay in
    memory.

    With `saved`, a ``--reload`` server's directory, `save_all` saves the live sessions
    there as the server stops. The server started next opens one there when its browser
    comes back, under the same id: its cookie, signed with the same key, still names it.

    With `saved` a `SessionFolder`, the sessions go to its path, which only this store uses
    while it serves (`open_folder`, `FolderLock`), and which holds the cookies' key
    (`secret_key`). Hibernation saves there, and `keep_all` saves the live sessions as the
    server stops. The next server opens them. A crash loses the sessions in memory only.

    With `per_tab`, each tab of a browser has a session of its own, whose id its address
    holds (`WebSession.tab`). The id alone opens nothing: each session belongs to the
    browser that the cookie names, which every request gives as `browser`.
    """

    def __init__(  # noqa: PLR0913 (each sets how the sessions live, by its name)
        self,
        build_session: Callable[[], tuple[MainView, Model | None]],
        *,
        ttl: float,
        max_sessions: int,
        saved: Path | SessionFolder | None = None,
        hibernation: Hibernation | None = None,
        logout_url: str | None = None,
        per_tab: bool = False,
        field_ids: FieldIds | None = None,
        kept_pages: int | None = _KEPT_PAGES,
        page_needs: PageNeeds = NO_NEEDS,
        settings: WebSettings = DEFAULT_SETTINGS,
    ) -> None:
        self._build_session = build_session
        #: numbers the views in the sessions' fields (`FieldIds`), the same in each: the
        #: app's, else made from the first session's main view
        self._field_ids = field_ids
        #: a session per tab of a browser, named by its address, rather than per browser
        self.per_tab = per_tab
        #: where each session's page logs the user out (`WebSettings.logout_url`)
        self._logout_url = logout_url
        #: how many pages each router keeps built (`WebSettings.kept_pages`)
        self._kept_pages = kept_pages
        #: what the app lets the page's scripts do (`WebSettings.page_needs`)
        self.page_needs = page_needs
        #: the limits of the files that each session takes
        self._settings = settings
        self._ttl = ttl
        #: when the next request checks every session's expiry (`time.monotonic`). The
        #: requests before it check only their own: a check of all holds the lock, which
        #: every request waits for
        self._next_expiry_check = -math.inf
        #: the oldest `last_seen` in memory at the last check of every session's expiry, or
        #: that check's time: none in memory expires before `ttl` after it, as each counts
        #: from its `last_seen` or later, and one that comes into memory later starts then
        self._oldest_use = -math.inf
        self._max_sessions = max_sessions
        self.hibernation = hibernation
        self._entries: dict[str, _Entry] = {}
        #: sessions being built, outside the lock: they count against `max_sessions` too
        self._building = 0
        #: the expired sessions that a thread closes (`_end_apart`), until each is closed: its
        #: id, user and browser
        self._ending: dict[tuple[str, str | None, str | None], threading.Event] = {}
        #: the closed sessions whose jobs' threads still run (`_note_working`)
        self._working: set[WebSession] = set()
        #: seconds that `left_for` knows where a page went
        self._left_ttl = max(ttl, _LEAVING_TIME)
        #: the user of each page that ended its session, where it went and when (`left_for`), the
        #: oldest first
        self._left: OrderedDict[str, tuple[str | None, str, float]] = OrderedDict()
        self._lock = threading.Lock()
        # absolute: the paths of its uploads, which the fields hold, are then too, on every
        # Python (`mkdtemp` gives a relative one in a relative folder before 3.12)
        folder = (
            saved._replace(path=saved.path.absolute()) if isinstance(saved, SessionFolder) else None
        )
        #: where the sessions on disk are, each in the directory of its id
        self._directory: Path | None = saved if isinstance(saved, Path) else None
        #: whether the store made `_directory`, and so removes it with the server
        self._owns_directory = False
        #: whether the code may change before a save opens: a `--reload` server's next
        #: process only. Another server opens its saves as they are: its fields' initial
        #: values may change at each build (a date)
        self._code_may_change = self._directory is not None
        self._folder = folder
        #: held while this store serves the folder's sessions; None when another may
        self._folder_lock: FolderLock | None = None
        #: the key that signs the cookies of the sessions in `folder`; None without one
        self.secret_key: str | None = None
        #: where the sessions keep their uploads: in `folder`, else (None) in the system's
        #: temporary folder, which a restart may empty
        self._uploads_folder: Path | None = None
        if folder is not None:
            self._directory = folder.path
            self._uploads_folder = folder.path / UPLOADS_FOLDER_NAME
            self.open_folder()
        elif self._directory is not None:
            # in the supervisor's folder: the next process takes them, with the sessions
            self._uploads_folder = self._directory / UPLOADS_FOLDER_NAME
            self._find_saved(self._directory)
        elif hibernation is not None:
            self._directory = Path(
                tempfile.mkdtemp(prefix="composeui-sessions-", dir=scratch_directory())
            )
            self._owns_directory = True

    def open_folder(self) -> None:
        """Take the folder for this store, and the sessions in it, unless it holds it already.

        As it's made, and as the server starts again after a stop (`keep_all`), which
        another server may have used meanwhile: `FolderInUseError` while one does.
        """
        assert self._folder is not None  # only a store with one opens it
        if self._folder_lock is not None:
            return
        # first: another server may be writing there
        lock = FolderLock(self._folder.path)
        try:
            claim(self._folder.path)
            self.secret_key = folder_key(self._folder.path)
            self._entries.clear()
            self._find_saved(self._folder.path)
            self._remove_unnamed_uploads()
        except BaseException:
            # this server doesn't start: the next one may
            lock.release()
            raise
        self._folder_lock = lock

    def close_folder(self) -> None:
        """Let another server use the folder, e.g. once this server failed to be made."""
        assert self._folder_lock is not None  # held since the store was made
        self._folder_lock.release()
        self._folder_lock = None

    def _find_saved(self, directory: Path) -> None:
        """Take the sessions that the previous process saved; remove what it left unfinished.

        In a folder, each is idle since its last request, which its save says
        (`SEEN_NAME`), else since the save: one idle for `ttl` while no server ran is
        dropped at the first request.
        """
        # a session's own names only: another program's files may be there too
        for path in directory.iterdir():
            if _is_session_name(path.name, _PARTIAL_SUFFIX):
                shutil.rmtree(path, ignore_errors=True)
            elif _SESSION_ID.fullmatch(path.name) is not None and path.is_dir():
                entry = _Entry(
                    None,
                    _Place.ON_DISK,
                    read_user(path / USER_NAME),
                    read_user(path / BROWSER_NAME),
                )
                if self._folder is not None:
                    seen = read_seen(path / SEEN_NAME)
                    # unreadable: the save's own time, never later than its last use
                    clock = path.stat().st_mtime if seen is None else seen
                    # never later than now: a clock set back would keep it longer
                    entry.last_seen = time.monotonic() - max(time.time() - clock, 0.0)
                self._entries[path.name] = entry

    def _remove_unnamed_uploads(self) -> None:
        """Make the folder of the sessions' uploads; remove those that no saved session names.

        E.g. the uploads of a session in memory that the crash of its server lost: nothing
        else would ever remove them.
        """
        assert self._directory is not None  # a session folder's
        assert self._uploads_folder is not None
        self._uploads_folder.mkdir(mode=0o700, exist_ok=True)
        named = {
            _saved_uploads(self._directory / session_id / _UPLOADS_NAME, self._uploads_folder)
            for session_id in self._entries
        }
        for path in self._uploads_folder.iterdir():
            # as `mkdtemp` names them: another program's files are left alone
            if path.name.startswith("composeui-") and path not in named:
                shutil.rmtree(path, ignore_errors=True)

    def get(
        self, session_id: Any, user: str | None = None, browser: str | None = None
    ) -> WebSession | None:
        """Return the session with this id (from a cookie, so of any type), or None.

        Only `user`'s session: another user's is no session for this request, even with its
        cookie. With `per_tab`, only `browser`'s too. One on disk is woken. One being saved
        or woken is waited for: the caller is never a route's coroutine, which would hold up
        the event loop.
        """
        found = self._find(session_id, user, browser, may_create=False)
        return None if found is None else found[1]

    def peek(
        self, session_id: Any, user: str | None = None, browser: str | None = None
    ) -> WebSession | None:
        """Return `user`'s session with this id if in memory, as it is, else None.

        Never wakes, waits for, nor counts as a use of the session, which can go idle: for a
        fetch that isn't the user's (`follows_only`). `visit` then counts it, if it should.
        """
        with self._lock:
            self._drop_expired_soon(session_id, time.monotonic())
            entry = self._entry(session_id, user, browser)
            return None if entry is None or entry.place is not _Place.LIVE else entry.session

    def visit(self, session_id: Any, user: str | None = None, browser: str | None = None) -> None:
        """Count a use of `user`'s session with this id now, if still in memory (`peek`)."""
        with self._lock:
            entry = self._entry(session_id, user, browser)
            if entry is not None and entry.place is _Place.LIVE:
                entry.last_seen = time.monotonic()

    def get_or_create(
        self, session_id: Any, user: str | None = None, browser: str | None = None
    ) -> tuple[str, WebSession] | None:
        """Return `user`'s session with this id as `get` does, else a new one with its own id.

        None while `max_sessions` are in memory. A full store refuses new sessions rather
        than dropping old ones: requests without a cookie, which anyone can send, would
        otherwise push out the users' own sessions and their unsaved work. A session on disk
        without room to wake is refused too, never replaced by a new one, which would take
        its cookie: the decision is one, under the lock, as a slot can free at any time.
        """
        return self._find(session_id, user, browser, may_create=True)

    def _find(
        self, session_id: Any, user: str | None, browser: str | None, *, may_create: bool
    ) -> tuple[str, WebSession] | None:
        """Find, wake or build `user`'s session, each step decided with the lock held."""
        ending: threading.Event | None = None
        while True:
            with self._lock:
                # one time for every check of the decision: a session found in time can't
                # expire in a later check, which would drop the entry that this one then wakes
                now = time.monotonic()
                self._drop_expired_soon(session_id, now)
                entry = self._entry(session_id, user, browser)
                if entry is None:
                    if not may_create or not self._has_room(now):
                        return None
                    self._building += 1
                    if isinstance(session_id, str):
                        ending = self._ending.get((session_id, user, browser))
                    break
                entry.claimed = True  # its browser's request, wherever the session is
                if entry.place is _Place.LIVE:
                    assert entry.session is not None  # in memory
                    entry.last_seen = time.monotonic()
                    return session_id, entry.session
                if entry.place is _Place.ON_DISK:
                    if not self._has_room(now):
                        return None
                    entry.place = _Place.WAKING
                    entry.settled = threading.Event()
                    break
                entry.touched = True
                settled = entry.settled
            assert settled is not None  # saving or waking
            settled.wait()
        if entry is None:
            if ending is not None:
                # its browser's own: the new one may need what the old one's model still holds
                ending.wait()
            return self._create(user, browser)
        return session_id, self._wake(session_id, entry)

    def _entry(self, session_id: Any, user: str | None, browser: str | None) -> _Entry | None:
        """Get the entry of `user` and `browser` with this id, else None. With the lock held.

        Another user's or browser's is left as it is, not woken nor waited for: their cookie
        may come back. Without `per_tab`, the cookie names the session, and no entry a
        browser.
        """
        entry = self._entries.get(session_id) if isinstance(session_id, str) else None
        if entry is None or entry.user != user or entry.browser != browser:
            return None
        return entry

    def is_at_hand(
        self, session_id: Any, user: str | None = None, browser: str | None = None
    ) -> bool:
        """Tell whether `get` answers at once: the session is in memory, or there is none."""
        with self._lock:
            entry = self._entry(session_id, user, browser)
            return entry is None or entry.place is _Place.LIVE

    def _drop_expired_soon(self, session_id: Any, now: float) -> None:
        """Drop the session with this id if it expired at `now`, and the others once in a while.

        Never serves an expired session. The others go with the first request that comes
        `_MAX_EXPIRY_INTERVAL` or more after the last check of all. Called with the lock held.
        """
        if now >= self._next_expiry_check:
            self._drop_expired(now)
            return
        entry = self._entries.get(session_id) if isinstance(session_id, str) else None
        if entry is not None and entry.is_expired(now, self._ttl):
            self._end_apart([session_id])

    def _has_room(self, now: float) -> bool:
        """Tell whether a session can come into memory, once those expired at `now` leave theirs.

        Called with the lock held.
        """
        if self._in_memory() < self._max_sessions:
            return True
        # none in memory expired since the last check: else each request without a cookie,
        # which anyone can send, would check every session of a full store again
        if now - self._oldest_use < self._ttl:
            return False
        self._drop_expired(now)
        return self._in_memory() < self._max_sessions

    def _in_memory(self) -> int:
        """Count the sessions in memory, or about to be. Called with the lock held."""
        on_disk = sum(entry.place is _Place.ON_DISK for entry in self._entries.values())
        return len(self._entries) - on_disk + self._building

    def _wake(self, session_id: str, entry: _Entry) -> WebSession:
        """Build the session again and open what `_hibernate` saved, outside the lock.

        Building runs the app's code, which may be slow: the other sessions go on.
        """
        assert self._directory is not None  # only a store with one has sessions on disk
        directory = self._directory / session_id
        try:
            session = self._built_session()
        except BaseException:
            # the app's code failed, maybe for a while: the save stays, for its next request
            with self._lock:
                entry.place = _Place.ON_DISK
                settled = self._settled(entry)
            settled.set()
            raise
        try:
            session.open_saved(directory)
        except BaseException:
            session.close()
            # the save can't be opened: its next request starts a new session, rather than
            # fail the same way
            with self._lock:
                self._entries.pop(session_id, None)
                settled = self._settled(entry)
            _remove_saved(directory, self._uploads_folder)
            settled.set()
            raise
        if self.per_tab:
            session.tab = session_id
        # not its uploads, which the session now holds
        shutil.rmtree(directory, ignore_errors=True)
        with self._lock:
            entry.session = session
            entry.place = _Place.LIVE
            entry.last_seen = time.monotonic()
            settled = self._settled(entry)
        settled.set()
        return session

    @staticmethod
    def _settled(entry: _Entry) -> threading.Event:
        """Take the event that the requests waiting for `entry` wait on, for the caller to set.

        Called with the lock held, in the change of place that ends the wait: a request may
        give the entry a new event as soon as the lock is released.
        """
        settled = entry.settled
        assert settled is not None  # saving or waking
        entry.settled = None
        return settled

    def _create(self, user: str | None, browser: str | None) -> tuple[str, WebSession]:
        """Build a new session of `user`, which `_find` made room for (`_building`)."""
        try:
            # built outside the store's lock: building runs app code, which may be slow
            session = self._built_session()
            session_id = secrets.token_urlsafe(32)
            if self.per_tab:
                session.tab = session_id
            entry = _Entry(session, _Place.LIVE, user, browser)
            entry.claimed = not self.per_tab
            with self._lock:
                self._entries[session_id] = entry
        finally:
            with self._lock:
                self._building -= 1
        return session_id, session

    def _built_session(self) -> WebSession:
        """Build a session, closing its model if the session can't take it."""
        main_view, model = self._build_session()
        try:
            with self._lock:
                if self._field_ids is None:
                    self._field_ids = FieldIds(main_view)
                field_ids = self._field_ids
            return WebSession(
                main_view,
                model,
                self._uploads_folder,
                self._logout_url,
                field_ids,
                kept_pages=self._kept_pages,
                page_needs=self.page_needs,
                settings=self._settings,
            )
        except BaseException:
            if model is not None:
                model.close()
            raise

    def hibernate_idle(self) -> None:
        """Save to disk each session idle for `idle` seconds that can be, and free it.

        One at a time: a request for a session waits only for its own.
        """
        hibernation = self.hibernation
        assert hibernation is not None  # only a store with one is swept
        with self._lock:
            now = time.monotonic()
            self._drop_expired(now)
            idle = [
                session_id
                for session_id, entry in self._entries.items()
                if entry.place is _Place.LIVE
                and not entry.unsaveable
                and now - entry.idle_since() >= hibernation.idle
            ]
            saved = self._saved_count()
        for session_id in idle:
            if saved >= hibernation.max_saved:
                return
            with self._lock:
                entry = self._entries.get(session_id)
                # used meanwhile, while another one was saved: not idle any more
                if (
                    entry is None
                    or entry.place is not _Place.LIVE
                    or time.monotonic() - entry.idle_since() < hibernation.idle
                ):
                    continue
                entry.place = _Place.SAVING
                entry.settled = threading.Event()
                entry.touched = False
            # counted once on disk: one that can't be saved leaves its place to the next
            saved += self._hibernate(session_id, entry)

    def _saved_count(self) -> int:
        """Count the sessions on disk, or being saved or woken. With the lock held."""
        return sum(entry.place is not _Place.LIVE for entry in self._entries.values())

    def _save(self, session_id: str, entry: _Entry) -> bool:
        """Save `entry`'s session into its directory, if it `can_hibernate`; tell whether it did.

        With its user, and in a folder with when it was last used (`idle_since`), as a clock
        time: the next process's `monotonic` starts elsewhere. Written beside it, then put
        in its place: a crash leaves only the partial one, which the next start removes.
        """
        assert self._directory is not None  # only a store with one saves
        session = entry.session
        assert session is not None  # in memory until now
        directory = self._directory / session_id
        partial = directory.with_name(f"{session_id}{_PARTIAL_SUFFIX}")
        try:
            # its requests wait on the store, or on its lock, as a timer does
            with session.lock:
                if not session.can_hibernate():
                    return False
                shutil.rmtree(partial, ignore_errors=True)
                # only the server's user reads it, wherever the folder is
                partial.mkdir(mode=0o700)
                # the same code opens it, but a `--reload` server's next process: a field
                # that starts with another value at each build, e.g. a date, would else be
                # taken for an edit of the code
                session.save_to(partial, code_edits=self._code_may_change)
                write_user(partial / USER_NAME, entry.user)
                write_user(partial / BROWSER_NAME, entry.browser)
                if self._folder is not None:
                    seen = time.time() - (time.monotonic() - entry.idle_since())
                    write_seen(partial / SEEN_NAME, seen)
                # complete, under its id: a crash before leaves only the partial one
                partial.replace(directory)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        return True

    def _hibernate(self, session_id: str, entry: _Entry) -> bool:
        """Save `entry`'s session into its directory, then free it, unless a request came.

        Tell whether it's on disk now.
        """
        session = entry.session
        assert session is not None  # in memory until now
        failed = False
        try:
            can_hibernate = self._save(session_id, entry)
        except Exception:
            LOGGER.exception("Can't save an idle session to disk: it stays in memory.")
            failed = True
            can_hibernate = False
        with self._lock:
            entry.unsaveable = failed
            kept = not can_hibernate or entry.touched
            if kept:
                entry.place = _Place.LIVE
            else:
                entry.place = _Place.ON_DISK
                entry.session = None
            settled = self._settled(entry)
        # only the requests that came during the save wait, and they keep it in memory
        settled.set()
        if kept:
            assert self._directory is not None  # where it was saved
            shutil.rmtree(self._directory / session_id, ignore_errors=True)
        else:
            session.suspend()
        return not kept

    @property
    def keeps_sessions(self) -> bool:
        """Whether the sessions outlive the server, in a `SessionFolder` (`keep_all`)."""
        return self._folder is not None

    def save_all(self) -> None:
        """Save every live session into `saved`, as a ``--reload`` server's process stops."""
        assert self._directory is not None  # only such a server's lifespan calls it
        self.wait_for_ends()
        with self._lock:
            sessions = [
                (session_id, entry.session, entry.user, entry.browser)
                for session_id, entry in self._entries.items()
                if entry.place is _Place.LIVE and entry.session is not None
            ]
        for session_id, session, user, browser in sessions:
            directory = self._directory / session_id
            directory.mkdir(exist_ok=True)
            with session.lock:
                # a job in a transaction would wait for the session, and the save for the job
                session.main_view.jobs._drop_runs()  # noqa: SLF001 (as they end with the process)
                session.save_to(directory)
            write_user(directory / USER_NAME, user)
            write_user(directory / BROWSER_NAME, browser)

    def drop_unclaimed(self, session_id: Any, user: str | None = None) -> bool:
        """Close `user`'s new session with this id that no browser came back for; else False.

        With `per_tab`, a client that keeps no cookie comes to its tab's address without the
        browser the session was made for: it would else get a new session at each request.
        """
        with self._lock:
            entry = self._entries.get(session_id) if isinstance(session_id, str) else None
            # one being saved or woken is left to its idle time: a thread works on it
            if (
                entry is None
                or entry.claimed
                or entry.user != user
                or entry.place in (_Place.SAVING, _Place.WAKING)
            ):
                return False
            del self._entries[session_id]
        self._end(session_id, entry)
        return True

    def drop(self, session_id: Any) -> None:
        """Close the live session with this id, as its app asked (e.g. Exit)."""
        with self._lock:
            entry = self._entries.get(session_id)
            if entry is None or entry.place is not _Place.LIVE:
                return
            del self._entries[session_id]
            assert entry.session is not None  # live
            departure = entry.session.departure
            if departure is not None:
                # at once: the page's next request may come before the session is closed
                self._note_left(departure, entry.user, time.monotonic())
        self._end(session_id, entry)

    def _note_left(self, departure: Departure, user: str | None, now: float) -> None:
        """Keep where a page of `user` went, and forget the oldest ones past the limit."""
        self._left[departure.page] = user, departure.url, now
        self._left.move_to_end(departure.page)
        while len(self._left) > _MAX_LEFT_PAGES:
            _, _, since = next(iter(self._left.values()))
            if now - since < _LEAVING_TIME:
                return
            self._left.popitem(last=False)

    def left_for(self, page: str | None, user: str | None) -> str | None:
        """Get where `page` went if it ended its own session, which was `user`'s, else None.

        The page can still be there: the next one is slow to come, or the network lost the answer
        that sent it there, such as while a laptop is closed. The store knows it for as long as
        its `ttl`, a minute at least. Only for `user`: another one can have logged in with the
        browser since, and the logout address would log that one out.
        """
        with self._lock:
            left = None if page is None else self._left.get(page)
        if left is None:
            return None
        owner, url, since = left
        return url if owner == user and time.monotonic() - since < self._left_ttl else None

    def keep_all(self) -> None:
        """Save every live session into the folder as the server stops, then let it go.

        Within `SessionFolder.max_saved` on disk, once the expired sessions are dropped. One
        that can't be saved, or finds no room, is closed. The next server gets the folder
        once the jobs of the closed ones are over: their uploads, in it, go only then, and it
        would take them for a crash's. Once no request runs, nor `hibernate_idle`.
        """
        assert self._folder is not None  # only a store with a folder keeps them
        lock = self._folder_lock
        assert lock is not None  # held since the server started
        self._folder_lock = None
        self.wait_for_ends()  # before another server takes the folder, where their uploads are
        now = time.monotonic()
        with self._lock:
            expired = [
                (session_id, self._entries.pop(session_id))
                for session_id, entry in list(self._entries.items())
                if entry.is_expired(now, self._ttl)
            ]
            live = [
                (session_id, entry)
                for session_id, entry in self._entries.items()
                if entry.place is _Place.LIVE
            ]
            saved = self._saved_count()
        try:
            for session_id, entry in expired:
                self._release(session_id, entry)
            for session_id, entry in live:
                if self._keep(session_id, entry, has_place=saved < self._folder.max_saved):
                    saved += 1
        finally:
            # also of the sessions closed before the stop, such as by Exit
            with self._lock:
                working = list(self._working)
            _release_after_workers(lock, working)

    def _keep(self, session_id: str, entry: _Entry, *, has_place: bool) -> bool:
        """Save one live session as the server stops, then release it; else close it.

        Without `has_place` on disk, it's closed, as the most saved sessions are there. Tell
        whether it was saved.
        """
        session = entry.session
        assert session is not None  # live
        kept = False
        if not has_place:
            try:
                # not said of one that couldn't be saved anyway
                could_be_saved = not entry.unsaveable and session.can_hibernate()
            except Exception:
                LOGGER.exception("Can't tell whether a session can be saved: it's lost.")
                could_be_saved = False
            if could_be_saved:
                LOGGER.warning("No room on disk for a session as the server stops: it's lost.")
        elif not entry.unsaveable:
            try:
                # exactly when it was used: no request comes after the stop
                kept = self._save(session_id, entry)
            except Exception:
                LOGGER.exception("Can't save a session as the server stops: it's lost.")
        if kept:
            # its entry stays: the next start reads the folder again (`open_folder`)
            try:
                session.suspend()
            except Exception:
                # e.g. an app's model failing to close: the next sessions are still saved
                LOGGER.exception("Can't release a session as the server stops.")
        else:
            with self._lock:
                self._entries.pop(session_id, None)
            self._release(session_id, entry)
        return kept

    def _release(self, session_id: str, entry: _Entry) -> None:
        """End a session, whatever its model does: the next ones are ended, or saved, too."""
        try:
            self._end(session_id, entry)
        except (Exception, SystemExit):
            # e.g. an app's model failing to close, or that quits as it does
            LOGGER.exception("Can't release a session.")

    def close_all(self) -> None:
        """Close every session as the server stops: nothing else removes their uploads.

        Once no request runs, nor `hibernate_idle`: no session is being saved or woken.
        """
        self.wait_for_ends()
        with self._lock:
            entries = list(self._entries.items())
            self._entries.clear()
        for session_id, entry in entries:
            self._end(session_id, entry)
        if self._owns_directory and self._directory is not None:
            shutil.rmtree(self._directory, ignore_errors=True)

    def _drop_expired(self, now: float) -> None:
        """Drop the sessions idle for `ttl` at `now`, in memory or on disk. With the lock held.

        A session in memory is idle from its last request's end (`idle_since`): a long one,
        such as a large download, keeps it.
        """
        self._next_expiry_check = now + min(self._ttl, _MAX_EXPIRY_INTERVAL)
        expired: list[str] = []
        oldest_use = now
        for session_id, entry in self._entries.items():
            if entry.is_expired(now, self._ttl):
                expired.append(session_id)
            # one on disk frees no place as it expires
            elif entry.place is not _Place.ON_DISK and entry.last_seen < oldest_use:
                oldest_use = entry.last_seen
        self._oldest_use = oldest_use
        if expired:
            self._end_apart(expired)

    def _end_apart(self, expired: list[str]) -> None:
        """Take the `expired` sessions out, and close them in a thread. With the lock held.

        The request that finds them expired is often another user's, and it holds the store's lock,
        maybe on the event loop: closing waits for a session's own lock and runs its model's
        `close`, for which every user would wait, and whose error this one would get.
        """
        entries = [(session_id, self._entries[session_id]) for session_id in expired]

        def end() -> None:
            while entries:
                # let go one by one: new sessions may take their place in memory already
                session_id, entry = entries.pop(0)
                key = (session_id, entry.user, entry.browser)
                self._release(session_id, entry)
                del entry
                with self._lock:
                    ended = self._ending.pop(key)
                ended.set()

        ender = threading.Thread(target=end, name="composeui-expired-sessions", daemon=True)
        # before they are taken out: without a thread to spare, they stay for the next check
        ender.start()
        for session_id in expired:
            entry = self._entries.pop(session_id)
            self._ending[session_id, entry.user, entry.browser] = threading.Event()

    def wait_for_ends(self) -> None:
        """Wait until the sessions expired so far are closed, as the server stops."""
        with self._lock:
            ending = list(self._ending.values())
        for ended in ending:
            ended.wait()

    def _note_working(self, session: WebSession) -> None:
        """Remember a closed session while its jobs' threads run: its uploads go after them."""
        if self._folder is None:
            return  # no other server waits for them

        def over() -> None:
            with self._lock:
                self._working.discard(session)

        with self._lock:
            self._working.add(session)
        session.main_view.jobs.after_workers(over)  # now if none runs

    def _end(self, session_id: str, entry: _Entry) -> None:
        """Close a session dropped from the store, in memory or on disk."""
        if entry.session is not None:
            try:
                entry.session.close()
            finally:
                self._note_working(entry.session)
        else:
            assert self._directory is not None  # where it is
            _remove_saved(self._directory / session_id, self._uploads_folder)
