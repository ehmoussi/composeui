"""The views that show text: labels, Markdown, images, logs, the console, metrics."""

from __future__ import annotations

import bisect
import enum
import functools
import io
import re
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Optional,
    Union,
    cast,
)

import attrs
from typing_extensions import assert_never, override

from composeui.core._views.base import (
    CONVERTER,
    OMIT,
    UI_TEXT,
    EnlargeMixin,
    LogType,
    View,
    _check_height,
    define_view,
    emit_if_made,
    main_view_of,
    notify_renderer,
    write_view_text,
)
from composeui.core.renderer import Renderer, RendererContainer
from composeui.core.signal import Signal, SignalNoArgs
from composeui.core.translation import (
    T,
)

if TYPE_CHECKING:
    from matplotlib.figure import Figure
    from typing_extensions import Unpack


class _MessageTimer:
    """Clears a message once its timeout passes, through its main view's renderer.

    On the GUI's thread, and on the web under the session's lock, even for a view that a
    page not built yet holds, without a renderer of its own, or while the session is built.
    """

    def __init__(self) -> None:
        self._timer: Optional[threading.Timer] = None

    def start(self, view: View, timeout: float, clear: Callable[[], None]) -> None:
        """Call `clear` in `timeout` seconds, instead of any call started before; never at 0."""
        self.cancel()
        if timeout > 0:
            timer = threading.Timer(timeout, lambda: self._dispatch(view, timer, clear))
            # a daemon: closing the app doesn't wait for the message to clear
            timer.daemon = True
            self._timer = timer
            timer.start()

    def cancel(self) -> None:
        """Take back the call started last, unless it's already on its way."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _dispatch(self, view: View, timer: threading.Timer, clear: Callable[[], None]) -> None:
        """Run `clear` on the renderer's thread, not the timer's own thread.

        `threading.Timer` calls its target on a dedicated background thread; a bound
        renderer (e.g. Qt) may only be touched from its GUI thread, so the actual
        mutation has to be marshaled through `Renderer.call_on_main_thread` instead
        of calling `clear` here directly. Through the main view's: a view on a page not
        built has none, and the web's takes the session's lock.
        """
        clear_if_current = functools.partial(self._clear_if_current, timer, clear)
        main_view = main_view_of(view)
        jobs = None if main_view is None else main_view.jobs
        if jobs is not None and jobs._takes_message_clears():  # noqa: SLF001 (the main view's own queue)
            # a web session being built, with no lock yet that the clear could wait for:
            # queued as the jobs' results until its render. A message of `build_main_view`
            # whose timer fires before the app holds the main view still clears here: nothing
            # is connected to it, and no reactive method has started. Once a Qt or Textual
            # app has ended, the clear is ignored there
            jobs._post(clear_if_current)  # noqa: SLF001 (the main view's own queue)
            return
        renderer = None if main_view is None else main_view.renderer
        if renderer is None:  # no application shows it yet
            renderer = view.renderer
        if renderer is not None:
            renderer.call_on_main_thread(clear_if_current)
        else:  # no application shows it, nor is it rendered: nothing else touches it
            clear_if_current()

    def _clear_if_current(self, timer: threading.Timer, clear: Callable[[], None]) -> None:
        # canceling a timer can't take back a clear already on its way
        if self._timer is timer:
            self._timer = None
            clear()


@define_view
class StatusBar(View):
    """A line at the bottom of the window that shows a short message to the user.

    `show_message` shows a message for `timeout` seconds. The message is not part of a study:
    New and Open clear the message shown, and an autosave restored, a web session woken from
    disk, or a reload starts with no message.
    """

    _renderer_key = "status_bar"

    #: a passing message, not study data: no load brings it back without its timer
    message: str = attrs.field(default="", metadata={OMIT: True})
    message_changed: Signal[str] = attrs.Factory(Signal[str])
    #: the seconds a message stays; the app's setup, not study data
    timeout: float = attrs.field(default=3.0, metadata={OMIT: True})
    _timer: _MessageTimer = attrs.field(
        factory=_MessageTimer, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    def show_message(self, message: str) -> None:
        """Show `message` for `timeout` seconds.

        With a `timeout` of 0, the message is not dismissed automatically.
        """
        self.message = message
        self._timer.start(self, self.timeout, self.clear_message)

    def clear_message(self) -> None:
        """Remove the message from the status bar."""
        self._timer.cancel()
        self.message = ""


@define_view
class StatusZones(View):
    """Views that stay shown at the right of the status bar, e.g. the app's state or a progress bar.

    Its view fields are the zones, in order: a `LabelView` for a state or a date, a
    `ProgressBarView` for a computation. Make it a field of the main view, which docks it in
    its ``status_bar``: a message of the bar leaves the zones shown.

    The zones show what the app does now: they are not part of a study. New and Open leave them
    as they are, and an autosave restored, a web session woken from disk, or a reload starts
    with the zones as the code builds them.
    """

    _renderer_key = "status_zones"


# class FileType(enum.Enum):
#     OpenFile = enum.auto()
#     SaveFile = enum.auto()


class NotificationPermission(enum.Enum):
    """Whether the system shows the app's notifications (`MainView.notify_system`)."""

    #: the system shows them
    GRANTED = "granted"
    #: the user refused them: only the browser's settings can allow them again
    DENIED = "denied"
    #: the browser asks the user first (`MainView.ask_system_notifications`)
    ASK = "ask"
    #: the backend or the browser has none: a page served without HTTPS, outside
    #: ``localhost``, a desktop without a notification area, or a terminal
    UNAVAILABLE = "unavailable"


@define_view
class NotificationBar(View):
    """A message above the page, with its severity, such as an error that stays until closed.

    `MainView.notify` shows one, e.g. why a file can't be saved, and `clear` removes it.
    A message replaces the one shown. An information goes after `timeout` seconds; a
    warning or an error stays until the user closes it (`closed`), or the app clears it.
    A study doesn't save it, and an Open keeps it. New keeps the main view's bar, and clears
    another one. New and Open clear the main view's warning of the values that an Open left out,
    and so does a Save into the file that they were left out of.
    """

    _renderer_key = "notification_bar"

    # the app's message, not study data: `UI_TEXT`, which New sets back
    message: str = attrs.field(default="", metadata={UI_TEXT: True})
    kind: LogType = attrs.field(default=LogType.INFO, metadata={UI_TEXT: True})
    #: the seconds an information stays; 0 keeps it until closed
    timeout: float = attrs.field(default=5.0, metadata={UI_TEXT: True})
    #: the name of the close button, which screen readers say
    close_text: str = attrs.field(default=T("Close"), metadata={UI_TEXT: True})
    #: the user closed the message, never emitted when the app clears it
    closed: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the title of the last message that went to the system's notifications too
    title: str = attrs.field(default="", init=False, metadata={OMIT: True})
    #: that message, kept once the bar no longer shows it: a page behind may fetch it later
    system_message: str = attrs.field(default="", init=False, metadata={OMIT: True})
    #: that message's `number`; 0 if none
    system_number: int = attrs.field(default=0, init=False, metadata={OMIT: True})
    #: whether the system shows the notifications: Qt sets it as it makes the window, the
    #: web's page as it loads and after an ask
    permission: NotificationPermission = attrs.field(
        default=NotificationPermission.UNAVAILABLE, init=False, metadata={OMIT: True}
    )
    #: counts the app's requests for the browser's permission (`ask_permission`)
    permission_asks: int = attrs.field(default=0, init=False, metadata={OMIT: True})
    #: the web's page reported another permission: as it loads, or the user's answer to an ask
    permission_changed: Signal[NotificationPermission] = attrs.Factory(
        Signal[NotificationPermission]
    )
    #: counts the messages shown: a close of an earlier one comes too late (see `dismiss`)
    _number: int = attrs.field(default=0, init=False, repr=False, eq=False, metadata={OMIT: True})
    _timer: _MessageTimer = attrs.field(
        factory=_MessageTimer, init=False, repr=False, eq=False, metadata={OMIT: True}
    )

    @property
    def number(self) -> int:
        """The number of the message shown, which a close button gives back to `dismiss`."""
        return self._number

    def show(
        self, message: str, kind: LogType = LogType.INFO, *, system_title: Optional[str] = None
    ) -> None:
        """Show `message` as `kind`, instead of the message shown.

        The same message again is the same one: only its timeout starts again. With a
        `system_title`, the system also shows it under that title when the app's window or tab
        isn't the one in front: the same message again is then another one.
        """
        if system_title is not None or (message, kind) != (self.message, self.kind):
            self._number += 1
        self.kind = kind
        self.message = message
        if system_title is not None:
            self.title = system_title
            self.system_message = message
            self.system_number = self._number  # last: the renderers send on its change
        timeout = self.timeout if kind == LogType.INFO else 0
        self._timer.start(self, timeout, self.clear)

    def ask_permission(self) -> None:
        """Ask the browser's user to allow the system's notifications, if it asks first.

        Only from a click's callback: a browser can refuse to ask without a recent click.
        Elsewhere than on the web, nothing happens.
        """
        self.permission_asks += 1

    def report_permission(self, permission: NotificationPermission) -> None:
        """Take `permission` as the browser's answer, and emit `permission_changed` if new."""
        if permission != self.permission:
            self.permission = permission
            emit_if_made(self, "permission_changed", permission)

    def clear(self) -> None:
        """Remove the message, without `closed`: the user didn't close it."""
        self._timer.cancel()
        self.message = ""

    def dismiss(self, number: int) -> None:
        """Remove the message `number` as the user closes it, and emit `closed`.

        A close of a message already gone or replaced does nothing: on the web, the
        page can show an earlier message for a moment.
        """
        if number != self._number or self.message == "":
            return
        self.clear()
        emit_if_made(self, "closed")


#: A zero-argument check: reads whatever state it needs itself (e.g. `self.text`
#: via a bound method) and returns an error message, or None if it passes.
Validator = Callable[[], Optional[str]]


@define_view
class LogMixin:
    """The fields of a message that a check (`validator`) writes, e.g. an error."""

    log_message: str = attrs.field(default="")
    log_type: LogType = attrs.field(default=LogType.ERROR)
    validator: Optional[Validator] = attrs.field(default=None, repr=False, metadata={OMIT: True})
    #: the row's check ran (`run_validator`), passing or not, e.g. for a form dialog's OK
    checked: SignalNoArgs = attrs.Factory(SignalNoArgs)

    def set_validator(
        self, validator: Validator, *signals: Signal[Unpack[tuple[Any, ...]]]
    ) -> None:
        """Wire `validator` to run against this row whenever any of `signals` fires.

        A failing (non-None) result is pushed into this row's own `log_message`/`log_type`,
        and a passing (None) result clears them. It doesn't run `validator` immediately: call
        `run_validator` afterward for an initial check. E.g. an empty required field should
        already show its error before the first edit.
        """
        self.validator = validator
        for signal in signals:
            signal.connect(self.run_validator)

    def run_validator(self, *_args: Any) -> None:
        """Re-run `validator`, if set, and push its result into the row's own log.

        Takes (and ignores) any positional arguments, so it can be connected directly to
        signals of any arity. E.g. a per-keystroke ``text_edited: Signal[str]``, or a
        no-argument ``editing_finished: SignalNoArgs``.
        """
        if self.validator is None:
            return
        message = self.validator()
        self.log_message = message or ""
        self.log_type = LogType.ERROR if message else LogType.INFO
        # most rows' isn't connected: don't make it. A mixin of views only
        emit_if_made(cast("View", self), "checked")

    def _check_again(self) -> None:
        if self.log_message != "":
            self.run_validator()


@define_view
class LogView(LogMixin, View):
    """A message to the user, for example an error, styled by its `log_type`.

    A new message replaces the last one. For a stream of output, see `ConsoleView`.

    The message is study data: a study saves and opens it, and New resets it. For a message
    of the app, such as the status of a run, tag `log_message` and `log_type` with `UI_TEXT`
    in a subclass.
    """

    _renderer_key = "log"


class TextRole(enum.Enum):
    """What a text is, which each backend shows in its own way."""

    BODY = enum.auto()
    TITLE = enum.auto()
    SUBTITLE = enum.auto()
    CAPTION = enum.auto()
    MUTED = enum.auto()
    ERROR = enum.auto()
    WARNING = enum.auto()
    SUCCESS = enum.auto()


@define_view
class LabelMixin:
    """The fields of a label: its `text` and its `role`."""

    text: str = attrs.field(default="", metadata={UI_TEXT: True})
    role: TextRole = attrs.field(default=TextRole.BODY, metadata={OMIT: True})


@define_view
class LabelView(LabelMixin, View):
    """Read-only text, for example a caption; each line break in it starts a new line."""

    _renderer_key = "label"


@define_view
class MarkdownMixin:
    """The fields of a Markdown view: its `text`."""

    #: read-only Markdown, e.g. a help page; its links open in the browser
    text: str = attrs.field(default="", metadata={UI_TEXT: True})


@define_view
class MarkdownView(MarkdownMixin, View):
    """Read-only Markdown text, for example a help page.

    Its links open in the browser. Raw HTML in the text is never read as markup.
    """

    _renderer_key = "markdown"

    #: the most height on screen, in pixels (a terminal line is about 16 pixels): the text
    #: scrolls the rest; None: as tall as its text, the column's spare height on Qt. The
    #: app's layout: a study doesn't save it
    max_height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )


def image_content(image: Union[Path, bytes, None]) -> Optional[bytes]:
    """Get the bytes of an `ImageView.image`; None without one, or for a file it can't read."""
    if isinstance(image, Path):
        try:
            return image.read_bytes()
        except OSError:
            return None
    return image


@define_view
class ImageView(EnlargeMixin, View):
    """An image from a file, from bytes, or from a Matplotlib figure.

    Without an image, or with one that the backend cannot draw, it shows its `description`.
    Textual shows it too, unless the terminal can draw the image with the `terminal-images` extra.
    An image never grows past its own size unless `height` asks for it, and it shrinks to
    the width it has. It keeps its proportions.

    A study saves neither `image` nor `height`: they are the app's, and a study's file must
    not name a file to show. Give the image again in `MainView.loaded`.
    """

    _renderer_key = "image"
    can_fill = True

    #: a file's path, read each time the image shows, or a file's content
    image: Union[Path, bytes, None] = attrs.field(default=None, metadata={OMIT: True})
    #: what the image shows, for a screen reader and where it cannot show
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: its height on screen, in pixels (a terminal's rows of about 16); None: its own
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )

    def show_figure(self, figure: Figure) -> None:
        """Show a Matplotlib `figure` as it is now, as a PNG image at the figure's own size."""
        content = io.BytesIO()
        figure.savefig(content, format="png")
        self.image = content.getvalue()


#: what ends a line, or starts it again ("\r"), in a console's text
_LINE_BREAKS = re.compile(r"(\r\n|\n|\r)")
#: a console's texts, by what they're for: its controls saving the text to a file, copying
#: it to the clipboard, and searching it, with the count of the matches
CONSOLE_TEXTS: Mapping[str, str] = {
    "save": T("Save output"),
    "copy": T("Copy all"),
    "copied": T("Copied"),
    "search": T("Search"),
    "matches": T("{current} of {count}"),
    "no_match": T("No match"),
}


#: an escape sequence of a terminal: a CSI one (a color, a cursor's move...), an OSC one (a
#: title, a link...), or another of two characters
_ESCAPE = re.compile(r"\x1b(?:\[([0-?]*)[ -/]*([@-~])|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
#: the start of one, cut at the end of a text: the next text ends it
_ESCAPE_START = re.compile(r"\x1b(?:\[[0-?]*[ -/]*|\][^\x07\x1b]*\x1b?)?\Z")
#: the 16 colors of ANSI escape codes, then their bright ones: readable on a light or dark page
_ANSI_COLORS = (
    "#000000", "#cd3131", "#0dbc79", "#e5e510", "#2472c8", "#bc3fbc", "#11a8cd", "#e5e5e5",
    "#666666", "#f14c4c", "#23d18b", "#f5f543", "#3b8eea", "#d670d6", "#29b8db", "#ffffff",
)  # fmt: skip


@attrs.frozen
class TextStyle:
    """How a part of a console's line looks, as its ANSI escape codes ask (see `ConsoleView`).

    Colors are "#rrggbb", None for the console's own.
    """

    foreground: Optional[str] = None
    background: Optional[str] = None
    is_bold: bool = False
    is_italic: bool = False
    is_underlined: bool = False


#: the style of text no escape code styled
PLAIN_TEXT = TextStyle()


#: where the 256 colors' 6 by 6 by 6 cube starts, after the 16 colors, then its grays
_CUBE_START = 16
_GRAYS_START = 232
#: the SGR codes turning a style on or off: the style, and its value
_SGR_FLAGS = {
    1: ("is_bold", True),
    3: ("is_italic", True),
    4: ("is_underlined", True),
    22: ("is_bold", False),
    23: ("is_italic", False),
    24: ("is_underlined", False),
}
#: the SGR codes of a color: what it colors, and its index (None for the console's own)
_SGR_COLORS: dict[int, tuple[str, Optional[int]]] = {
    **{30 + index: ("foreground", index) for index in range(8)},
    **{90 + index: ("foreground", 8 + index) for index in range(8)},
    39: ("foreground", None),
    **{40 + index: ("background", index) for index in range(8)},
    **{100 + index: ("background", 8 + index) for index in range(8)},
    49: ("background", None),
}
#: the SGR codes of a color given next: by its index (5, then it), or red, green, blue (2)
_SGR_EXTENDED = {38: "foreground", 48: "background"}
_INDEXED, _RGB = 5, 2


def _ansi_color(index: int) -> str:
    """Get the color of an ANSI code's index: 16 colors, a 6 by 6 by 6 cube, then grays."""
    if index < _CUBE_START:
        return _ANSI_COLORS[index]
    if index < _GRAYS_START:
        cube = index - _CUBE_START
        steps = (cube // 36, cube // 6 % 6, cube % 6)
        return "#{:02x}{:02x}{:02x}".format(*(0 if step == 0 else 55 + 40 * step for step in steps))
    gray = 8 + 10 * (min(index, 255) - _GRAYS_START)
    return f"#{gray:02x}{gray:02x}{gray:02x}"


def _styled(style: TextStyle, parameters: str) -> TextStyle:
    """Get `style` as an SGR escape code (``ESC [ parameters m``) changes it."""
    codes = [int(code) if code.isdigit() else 0 for code in re.split("[;:]", parameters or "0")]
    changes: dict[str, Any] = {}
    index = 0
    while index < len(codes):
        code = codes[index]
        if code == 0:
            style, changes = PLAIN_TEXT, {}
        elif code in _SGR_FLAGS:
            name, value = _SGR_FLAGS[code]
            changes[name] = value
        elif code in _SGR_COLORS:
            name, color = _SGR_COLORS[code]
            changes[name] = None if color is None else _ansi_color(color)
        elif code in _SGR_EXTENDED and index + 2 < len(codes):
            kind, values = codes[index + 1], codes[index + 2 :]
            if kind == _INDEXED:
                changes[_SGR_EXTENDED[code]] = _ansi_color(min(values[0], 255))
                index += 2
            elif kind == _RGB and len(values) >= len("rgb"):
                rgb = [min(value, 255) for value in values[:3]]
                changes[_SGR_EXTENDED[code]] = "#{:02x}{:02x}{:02x}".format(*rgb)
                index += 4
            else:  # an unknown kind, or cut short: its values can't be told from codes
                index = len(codes)
        index += 1
    return attrs.evolve(style, **changes)


def find_in_lines(lines: Sequence[str], query: str) -> list[tuple[int, int, int]]:
    """Find `query` in a console's `lines`, as its search does: plain text, any case.

    Get each match's line, start and end, in order; none for an empty query.
    """
    if query == "":
        return []
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    return [
        (index, match.start(), match.end())
        for index, line in enumerate(lines)
        for match in pattern.finditer(line)
    ]


def matches_text(texts: Mapping[str, str], query: str, current: int, count: int) -> str:
    """Get a search's count of matches, in the words of `texts`: none without a search."""
    if query == "":
        return ""
    if count == 0:
        return texts.get("no_match", "")
    return texts.get("matches", "").format(current=current, count=count)


def follow_match(
    matches: Sequence[tuple[int, int, int]], first_line: int, current: Optional[tuple[int, int]]
) -> int:
    """Get the index of a search's current match among `matches`, after lines came or went.

    `current` is the match shown before, as its line's number, counted from the first line
    ever shown, and its start; `first_line` is the number of `matches`' first line. The
    match is the same one, or the next if it went, else the last; the first without one.
    """
    if current is None or len(matches) == 0:
        return 0
    for index, (line, start, _end) in enumerate(matches):
        if (first_line + line, start) >= current:
            return index
    return len(matches) - 1


def shown_badge(
    delta: Optional[float], delta_text: str, delta_format: str, better: Better
) -> tuple[str, int]:
    """Get the text of a metric's badge and its sign (`badge_sign`); "" and 0 without a change."""
    if delta is None:
        return "", 0
    return MetricView.badge(delta, delta_text, delta_format), MetricView.badge_sign(delta, better)


class TextSearch:
    """Which match of its search a text shows, as the user steps and as its lines come and go."""

    def __init__(self) -> None:
        self.query = ""
        self._index = 0
        #: the match shown: its line's number, from the first line ever, and its start
        self._match: Optional[tuple[int, int]] = None

    def start(self, query: str) -> None:
        """Search `query` from the first match."""
        self.query = query
        self._index = 0
        self._match = None

    def step(self, count: int, *, is_backwards: bool) -> bool:
        """Go to the next of `count` matches, or the previous, around the ends; False if none."""
        if count == 0:
            return False
        self._index = (self._index + (-1 if is_backwards else 1)) % count
        self._match = None
        return True

    def follow(self, matches: Sequence[tuple[int, int, int]], first_line: int = 0) -> int:
        """Get the number of the match to show among `matches`, from 1; 0 without a match.

        After a change of the lines, it is the same match, or the next one (`follow_match`).
        """
        if self._match is not None:
            self._index = follow_match(matches, first_line, self._match)
        if len(matches) == 0:
            self._index = 0
            return 0
        self._index = min(self._index, len(matches) - 1)
        line, start, _end = matches[self._index]
        self._match = (first_line + line, start)
        return self._index + 1


@attrs.frozen
class _ConsoleContent:
    """What a `ConsoleView` shows, as a session keeps it (`View._session_content`)."""

    lines: list[str]
    line_styles: list[tuple[tuple[int, int, TextStyle], ...]]
    last_line: str
    last_line_styles: list[tuple[int, int, TextStyle]]
    is_returned: bool
    line_count: int
    style: TextStyle
    escape: str
    #: a default: a session saved before the console marked lines has none
    mark: Optional[tuple[int, LogType]] = None


@define_view
class ConsoleView(EnlargeMixin, View):
    r"""Plain text that the app adds to as it comes, for example the output of a process.

    `append` adds text: "\n" ends a line, and "\r" starts the line again, as a terminal
    shows a progress line. The view keeps the last `max_lines` lines and drops the oldest.
    Set `text` to replace the text, or call `clear`. The view shows the text as it is,
    never as markup, and scrolls to its end as text comes, unless the user scrolled up.
    `show_line` scrolls to a line and marks it, e.g. the error found in a solver's output.
    `line_filter` shows only some of the lines, e.g. the errors, and keeps the others.
    With `can_enlarge`, the user enlarges the view to the whole window, to read a long text.

    Its text is the app's output, not study data: never saved, loaded or reset. A session
    keeps it, with its colors, as it keeps the tab shown. For a
    single message to the user, such as an error, see `LogView`. The user saves the text
    to a file (`export_text`), named `export_filename` at first, or copies it all. The
    user searches the text too: plain text, any case, as `find_in_lines` finds it. Copy
    and search take the lines shown; the file saved takes the whole text.

    The text loses the escape sequences of a terminal, such as the ANSI codes coloring a
    solver's output, so it reads, searches and saves as plain text. With `ansi_colors`,
    the view shows the colors and styles those codes ask for (`line_styles`).
    """

    _renderer_key = "console"
    can_fill = True

    def _trim(self, _attribute: attrs.Attribute[Any], max_lines: int) -> int:
        self._drop_oldest(max_lines)
        return max_lines

    #: the most lines kept, the line being written not counted; the oldest go first
    max_lines: int = attrs.field(
        default=10_000,
        validator=attrs.validators.ge(1),
        on_setattr=[attrs.setters.validate, _trim, notify_renderer],
        metadata={OMIT: True},
    )
    _lines: deque[str] = attrs.field(
        factory=deque[str], init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    _last_line: str = attrs.field(default="", init=False, repr=False, metadata={OMIT: True})
    #: a "\r" ended the text so far: the next text starts the last line again
    _is_returned: bool = attrs.field(default=False, init=False, repr=False, metadata={OMIT: True})
    _line_count: int = attrs.field(default=0, init=False, repr=False, metadata={OMIT: True})
    #: whether it shows the colors and styles of the text's ANSI escape codes
    ansi_colors: bool = attrs.field(default=False, metadata={OMIT: True})
    _line_styles: deque[tuple[tuple[int, int, TextStyle], ...]] = attrs.field(
        factory=deque, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    _last_line_styles: list[tuple[int, int, TextStyle]] = attrs.field(
        factory=list, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: the style the escape codes so far ask for, for the next text
    _style: TextStyle = attrs.field(
        default=PLAIN_TEXT, init=False, repr=False, metadata={OMIT: True}
    )
    #: an escape sequence cut at the end of the text so far: the next text ends it
    _escape: str = attrs.field(default="", init=False, repr=False, metadata={OMIT: True})
    #: the line `show_line` marked, from the first line ever, and its level
    _mark: Optional[tuple[int, LogType]] = attrs.field(
        default=None, init=False, repr=False, metadata={OMIT: True}
    )
    #: how many times `show_line` marked one: the web scrolls to the line as it changes
    _mark_shows: int = attrs.field(
        default=0, init=False, repr=False, eq=False, metadata={OMIT: True}
    )
    #: see `line_filter`: its renderer shows a change once the view holds it
    _line_filter: Optional[Callable[[str], bool]] = attrs.field(
        default=None, alias="line_filter", repr=False, metadata={OMIT: True}
    )
    #: the numbers of the lines kept that `line_filter` shows; None without a filter
    _shown: Optional[deque[int]] = attrs.field(
        default=attrs.Factory(
            lambda self: None if self._line_filter is None else deque(), takes_self=True
        ),
        init=False,
        repr=False,
        eq=False,
        metadata={OMIT: True},
    )
    #: the lines ended that `line_filter` showed since it was set, the dropped ones too
    _shown_count: int = attrs.field(default=0, init=False, repr=False, metadata={OMIT: True})
    #: the texts of its controls, by what they're for (see `CONSOLE_TEXTS`)
    texts: dict[str, str] = attrs.field(
        factory=lambda: dict(CONSOLE_TEXTS), metadata={UI_TEXT: True}
    )
    #: the name offered for the file the text is saved to
    export_filename: str = attrs.field(default="output.txt", metadata={OMIT: True})
    #: the height of its text on screen, in pixels (a terminal's rows of about 16); None: the
    #: backend's own, the column's spare height on Qt and Textual, about 22 lines on the web
    height: Optional[int] = attrs.field(
        default=None, validator=[_check_height], metadata={OMIT: True}
    )

    @property
    def text(self) -> str:
        """Get the lines kept, then the line being written."""
        return "\n".join([*self._lines, self._last_line])

    @text.setter
    def text(self, text: str) -> None:
        self._lines.clear()
        self._line_styles.clear()
        self._last_line = ""
        self._last_line_styles = []
        self._is_returned = False
        self._style = PLAIN_TEXT
        self._escape = ""
        self._mark = None
        self._shown = None if self.line_filter is None else deque()
        self._shown_count = 0
        self._add(text)
        self._refresh("text")

    @property
    def line_filter(self) -> Optional[Callable[[str], bool]]:
        """Get the function that tells whether a line shows, from its text: None shows all.

        Set it to show only some of the lines, e.g. the errors; the others stay, to show
        when it changes. It decides as each line ends, and for the line being written. A
        filter that raises leaves the console as it was.
        """
        return self._line_filter

    @line_filter.setter
    def line_filter(self, line_filter: Optional[Callable[[str], bool]]) -> None:
        shown = self._shown_of(line_filter)  # first: the filter may raise
        self._line_filter, self._shown = line_filter, shown
        self._shown_count = len(self.shown_numbers)
        self._refresh("line_filter")

    @property
    def lines(self) -> Sequence[str]:
        """Get the lines kept, each ended, the oldest first."""
        return self._lines

    @property
    def last_line(self) -> str:
        """Get the line being written: the text after the last line's end."""
        return self._last_line

    @property
    def line_styles(self) -> Sequence[tuple[tuple[int, int, TextStyle], ...]]:
        """Get the styled parts of each line kept, as `lines`: start, end and style."""
        return self._line_styles

    @property
    def last_line_styles(self) -> Sequence[tuple[int, int, TextStyle]]:
        """Get the styled parts of the line being written: start, end and style."""
        return self._last_line_styles

    @property
    def line_count(self) -> int:
        """Get how many lines have ended since the view was built, the dropped ones too."""
        return self._line_count

    @property
    def first_line(self) -> int:
        """Get the number of the oldest line kept, counted as `line_count` counts.

        The line `index` of `lines` is the line `first_line + index`, and the line being
        written is the line `line_count`.
        """
        return self._line_count - len(self._lines)

    @property
    def shown_numbers(self) -> Sequence[int]:
        """Get the numbers of the lines kept that `line_filter` shows, the oldest first.

        The numbers count the lines as `line_count` does; without a filter, all the lines
        kept.
        """
        return range(self.first_line, self._line_count) if self._shown is None else self._shown

    @property
    def shown_count(self) -> int:
        """Get how many lines `line_filter` has shown, the dropped ones too.

        Without a filter, `line_count`; with one, the lines ended since the filter or the
        text was set. The line `index` of `shown_numbers` is the line shown
        `shown_count - len(shown_numbers) + index`.
        """
        return self._line_count if self._shown is None else self._shown_count

    @property
    def mark(self) -> Optional[tuple[int, LogType]]:
        """Get the line `show_line` marked and its level, or None.

        The mark goes when its line is dropped, or when the text is replaced.
        """
        return self._mark

    def show_line(self, number: int, level: LogType = LogType.INFO) -> None:
        """Scroll to the line `number` and mark it, in the theme's color of `level`.

        `number` counts the lines as `line_count` does, from `first_line` to `line_count`,
        the line being written. The console stops following its end, even when the line
        is in the last screen, until the user scrolls back to the end. A new call moves
        the mark, or scrolls to it again. A line that `line_filter` hides shows its mark
        once the filter shows it.

        Raises `ValueError` for a line dropped already or not written yet.
        """
        if not self.first_line <= number <= self._line_count:
            msg = (
                f"The console has the lines {self.first_line} to {self._line_count}, "
                f"not the line {number}."
            )
            raise ValueError(msg)
        self._mark = (number, level)
        self._mark_shows += 1
        self._refresh("mark")

    def append(self, text: str) -> None:
        """Add `text` at the end, e.g. the output a process has written since the last call."""
        self._add(text)
        self._refresh("line_count")

    def clear(self) -> None:
        """Remove the whole text."""
        self.text = ""

    def export_text(self, path: Path) -> None:
        """Write the text to the file `path`, in UTF-8, and say how it went.

        Outside a main view, a failure raises `OSError` instead.
        """
        write_view_text(self, path, self.text, self.tr("Saved the output to {name}."))

    def _add(self, text: str) -> None:
        text, self._escape = self._escape + text, ""
        cut = _ESCAPE_START.search(text)
        if cut is not None:
            text, self._escape = text[: cut.start()], text[cut.start() :]
        start = 0
        for escape in _ESCAPE.finditer(text):
            self._add_text(text[start : escape.start()])
            if escape.group(2) == "m":  # a color or a style; the other sequences go
                self._style = _styled(self._style, escape.group(1))
            start = escape.end()
        self._add_text(text[start:])
        self._drop_oldest(self.max_lines)

    def _add_text(self, text: str) -> None:
        """Add `text`, without escape sequences, in the current style."""
        for part in _LINE_BREAKS.split(text.replace("\x1b", "")):
            if part in ("\n", "\r\n"):
                if self._shown is not None and self._shows(self._last_line):
                    self._shown.append(self._line_count)
                    self._shown_count += 1
                self._lines.append(self._last_line)
                self._line_styles.append(tuple(self._last_line_styles))
                self._line_count += 1
                self._last_line, self._last_line_styles = "", []
                self._is_returned = False
            elif part == "\r":
                # a "\n" may come next, in the next text: the line then ends as it is
                self._is_returned = True
            elif part != "":
                if self._is_returned:
                    self._last_line, self._last_line_styles = "", []
                start = len(self._last_line)
                self._last_line += part
                styles = self._last_line_styles
                if styles and styles[-1][1:] == (start, self._style):  # one part, longer
                    styles[-1] = (styles[-1][0], len(self._last_line), self._style)
                elif self._style != PLAIN_TEXT:
                    styles.append((start, len(self._last_line), self._style))
                self._is_returned = False

    def _drop_oldest(self, max_lines: int) -> None:
        while len(self._lines) > max_lines:
            self._lines.popleft()
            self._line_styles.popleft()
        first_line = self.first_line
        while self._shown and self._shown[0] < first_line:
            self._shown.popleft()
        if self._mark is not None and self._mark[0] < self.first_line:
            self._mark = None  # its renderer drops it with its line

    @override
    def _session_content(self) -> object:
        if (
            self.text == ""
            and self._style == PLAIN_TEXT
            and self._escape == ""
            and self._mark is None
        ):
            return None
        return CONVERTER.unstructure(
            _ConsoleContent(
                list(self._lines),
                list(self._line_styles),
                self._last_line,
                list(self._last_line_styles),
                self._is_returned,
                self._line_count,
                self._style,
                self._escape,
                self._mark,
            )
        )

    @override
    def _load_session_content(self, content: object) -> None:
        saved = CONVERTER.structure(content, _ConsoleContent)
        self._lines = deque(saved.lines)
        self._line_styles = deque(saved.line_styles)
        self._last_line = saved.last_line
        self._last_line_styles = list(saved.last_line_styles)
        self._is_returned = saved.is_returned
        self._line_count = saved.line_count
        self._style = saved.style
        self._escape = saved.escape
        self._mark = saved.mark
        # the code may keep fewer lines now
        self._drop_oldest(self.max_lines)
        self._shown = self._shown_of(self.line_filter)
        self._shown_count = len(self.shown_numbers)
        self._refresh("text")

    def _shows(self, line: str) -> bool:
        """Tell whether `line_filter` shows `line`."""
        return self.line_filter is None or self.line_filter(line)

    def _shown_of(self, line_filter: Optional[Callable[[str], bool]]) -> Optional[deque[int]]:
        """Get the numbers of the lines kept that `line_filter` shows; None without one."""
        if line_filter is None:
            return None
        first_line = self.first_line
        return deque(
            first_line + index for index, line in enumerate(self._lines) if line_filter(line)
        )

    def _refresh(self, name: str) -> None:
        """Show the change: not a field's, which the renderer would hear by itself."""
        renderer = self.renderer
        if isinstance(renderer, (Renderer, RendererContainer)):
            renderer.refresh_attribute(name, getattr(self, name))


def shown_lines_after(
    console: ConsoleView, count: int
) -> tuple[list[str], list[tuple[tuple[int, int, TextStyle], ...]]]:
    """Get the lines kept that the console shows and that ended after the first `count`.

    Get their styles too, as `ConsoleView.line_styles` gives them: with `first_line`, all
    the lines shown; with the count shown before, the ones new since.
    """
    wanted: set[int] = set()
    for number in reversed(console.shown_numbers):  # from the end: the new lines are few
        if number < count:
            break
        wanted.add(number)
    lines: list[str] = []
    styles: list[tuple[tuple[int, int, TextStyle], ...]] = []
    # from the end too: a deque reads its middle item by item
    numbers = range(console.line_count - 1, min(wanted, default=console.line_count) - 1, -1)
    for number, line, line_styles in zip(
        numbers, reversed(console.lines), reversed(console.line_styles)
    ):
        if number in wanted:
            lines.append(line)
            styles.append(line_styles)
    lines.reverse()
    styles.reverse()
    return lines, styles


def shown_last_line(console: ConsoleView) -> tuple[str, Sequence[tuple[int, int, TextStyle]]]:
    """Get the line being written as the console shows it, and its styles: empty if hidden."""
    line_filter = console.line_filter
    if line_filter is None or line_filter(console.last_line):
        return console.last_line, console.last_line_styles
    return "", ()


def shown_index(console: ConsoleView, number: int) -> Optional[int]:
    """Get the place among the lines shown of the line `number`, or None if hidden.

    The line being written comes after the lines kept that the console shows.
    """
    numbers = console.shown_numbers
    if number == console.line_count:
        line_filter = console.line_filter
        is_shown = line_filter is None or line_filter(console.last_line)
        return len(numbers) if is_shown else None
    index = bisect.bisect_left(numbers, number)
    return index if index < len(numbers) and numbers[index] == number else None


_MAX_METRIC_FORMAT_LENGTH = 64
_MAX_METRIC_FORMAT_COMPONENT = 1000


def _check_delta_format(_view: MetricView, _attribute: attrs.Attribute[Any], value: str) -> None:
    # A saved study controls this format: bound it before formatting allocates its output.
    if len(value) > _MAX_METRIC_FORMAT_LENGTH or any(
        int(number) > _MAX_METRIC_FORMAT_COMPONENT for number in re.findall(r"\d+", value)
    ):
        msg = (
            f"MetricView.delta_format must have at most {_MAX_METRIC_FORMAT_LENGTH} characters, "
            f"with width and precision at most {_MAX_METRIC_FORMAT_COMPONENT}."
        )
        raise ValueError(msg)
    format(0.0, value)


class Better(enum.Enum):
    """The way a metric's figure is better: it gives the color of the badge of its change."""

    #: a higher figure is better, e.g. completed tasks: a rise is green, a fall is red
    HIGHER = enum.auto()
    #: a lower figure is better, e.g. failed jobs: a fall is green, a rise is red
    LOWER = enum.auto()
    #: neither is better, e.g. a temperature: the badge is always gray
    NEITHER = enum.auto()


@define_view
class MetricView(View):
    """A figure read at a glance, e.g. the jobs running, and how much it changed.

    A row of them in a `HorizontalView` makes a dashboard's summary.
    """

    _renderer_key = "metric"

    #: what the figure counts, e.g. "Running"
    label: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the figure as shown, formatted by the app, e.g. "3" or "12.5 GB"
    value: str = attrs.field(default="")
    #: how much the figure changed; None shows no badge; its sign and `better` give its color
    delta: Optional[float] = attrs.field(default=None)
    #: after the change in its badge, e.g. "since yesterday"
    delta_text: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: Python number format for the change's magnitude, e.g. ".1f" or ".1%"; the app's setup,
    #: not study data
    delta_format: str = attrs.field(
        default=".15g", validator=[_check_delta_format], metadata={OMIT: True}
    )
    #: which way the figure is better: a change that way is green; left out of a study
    better: Better = attrs.field(default=Better.HIGHER, metadata={OMIT: True})

    @staticmethod
    def badge_sign(delta: float, better: Better) -> int:
        """Get 1 for a change the way `better` says, -1 for the other way, 0 for no color.

        Take the values separately, as a renderer refreshes one before the view holds it.
        """
        if better is Better.HIGHER:
            return int(delta > 0) - int(delta < 0)
        if better is Better.LOWER:
            return int(delta < 0) - int(delta > 0)
        if better is Better.NEITHER:
            return 0
        assert_never(better)

    @staticmethod
    def badge(delta: float, delta_text: str, delta_format: str = ".15g") -> str:
        """Get the badge's text, e.g. "↑ 2 since yesterday", a fall "↓ 2", no change "→ 0".

        Take the values separately, as a renderer refreshes one before the view holds it.
        """
        arrow = "↑" if delta > 0 else "↓" if delta < 0 else "→"
        # The default's 15 digits hide float noise and keep counts below 1e15 out of exponents.
        text = f"{arrow} {abs(delta):{delta_format}}"
        return f"{text} {delta_text}" if delta_text != "" else text
