"""The web renderers of what a page shows: metrics, labels, images, Markdown, consoles, logs.

And the messages around it: the notification above the page and the status bar.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from markupsafe import Markup
from typing_extensions import assert_never, override

from composeui.core.renderer import ViewLike
from composeui.core.view import (
    FormRowView,
    NotificationBar,
    NotificationPermission,
    StatusBar,
    StatusZones,
)
from composeui.webcore.markup import Html

if TYPE_CHECKING:
    from pathlib import Path

import hashlib
from typing import TYPE_CHECKING

from markdown_it import MarkdownIt
from typing_extensions import Protocol

from composeui.core._views.content import shown_index, shown_last_line, shown_lines_after
from composeui.core.backend import image_content
from composeui.core.view import ConsoleView, LogType, MetricView, TextRole, TextStyle
from composeui.webcore.webrenderer import (
    WebRenderer,
    _icon,
    _is_shown,
    _view_html,
    is_index,
    max_height_style,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from composeui.core.translation import TranslatedText
    from composeui.core.view import Better


class MetricViewLike(ViewLike, Protocol):
    label: str
    value: str
    delta: float | None
    delta_text: str
    delta_format: str
    better: Better


class WebMetricRenderer(WebRenderer[MetricViewLike]):
    """A daisyUI stat: its label, its value, and its change as a badge colored by `better`."""

    _role = "metric"

    def __init__(self, view: MetricViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "label": self._mark_dirty,
                "value": self._mark_dirty,
                "delta": self._mark_dirty,
                "delta_text": self._mark_dirty,
                "delta_format": self._mark_dirty,
                "better": self._mark_dirty,
            }
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        delta = self._view.delta
        badge = ""
        if delta is not None:
            sign = MetricView.badge_sign(delta, self._view.better)
            color = "badge-success" if sign > 0 else "badge-error" if sign < 0 else "badge-ghost"
            text = MetricView.badge(delta, self._view.delta_text, self._view.delta_format)
            badge = Html(
                '<div class="stat-desc"><span class="badge badge-soft {}">{}</span></div>'
            ).format(color, text)
        return Html(
            '<div {root_attributes} class="stat px-0">'
            '<div class="stat-title">{label}</div>'
            '<div class="stat-value">{value}</div>{badge}</div>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            label=self._view.label,
            value=self._view.value,
            badge=badge,
        )


class LabelViewLike(ViewLike, Protocol):
    text: str
    role: TextRole


#: the tag of a role's text and its classes; the page's `<h1>` is the app's title
_ROLE_MARKUP = {
    TextRole.BODY: ("span", ""),
    TextRole.TITLE: ("h2", "text-xl font-bold"),
    TextRole.SUBTITLE: ("h3", "font-semibold text-base-content/70"),
    TextRole.CAPTION: ("span", "text-sm text-base-content/70"),
    TextRole.MUTED: ("span", "text-base-content/70"),
    TextRole.ERROR: ("span", "text-error"),
    TextRole.WARNING: ("span", "text-warning"),
    TextRole.SUCCESS: ("span", "text-success"),
}


class WebLabelRenderer(WebRenderer[LabelViewLike]):
    _role = "label"

    def __init__(self, view: LabelViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update({"text": self._mark_dirty, "role": self._mark_dirty})

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        tag, classes = _ROLE_MARKUP[self._view.role]
        # pre-line keeps the text's line breaks, as Qt and Textual do, and collapses its spaces;
        # wrap-anywhere breaks a word longer than the line, such as a path, as they do too
        return Html(
            '<{tag} {attributes} class="whitespace-pre-line wrap-anywhere {classes}">{text}</{tag}>'
        ).format(
            tag=tag,
            attributes=self._root_attributes(oob=oob),
            classes=classes,
            text=self._view.text,
        )


class ImageViewLike(ViewLike, Protocol):
    image: Path | bytes | None
    description: str
    height: int | None


#: how the image types a browser shows start, with their media types; the rest of a view's
#: content, such as a text file that a user named, is never served
_IMAGE_STARTS = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"BM", "image/bmp"),
    (b"\x00\x00\x01\x00", "image/x-icon"),
)
#: the bytes of a file read to find its `<svg>` tag, after an XML header, a comment or a doctype
_SVG_HEADER_SIZE = 4096


def _image_media_type(content: bytes) -> str | None:
    """Get the media type of an image from how it starts; None if it isn't one."""
    for start, media_type in _IMAGE_STARTS:
        if content.startswith(start):
            return media_type
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    header = content[:_SVG_HEADER_SIZE]
    if header.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") and b"<svg" in header:
        return "image/svg+xml"
    return None


def _image_version(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:16]


class WebImageRenderer(WebRenderer[ImageViewLike]):
    """An `<img>` that the session's own route serves, or its description without an image.

    Not the process's registry of icons: an image can be private to its session. Not a
    `data:` address either: each swap of the fragment would send it again.
    """

    _role = "image"

    def __init__(self, view: ImageViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "image": self._mark_dirty,
                "description": self._mark_dirty,
                "height": self._mark_dirty,
            }
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        content = image_content(self._view.image)
        if content is None or _image_media_type(content) is None:
            return Html("<span {}>{}</span>").format(
                self._root_attributes(oob=oob), self._view.description
            )
        height = self._view.height
        image = Html(
            '<img {} class="max-w-full self-start object-contain object-left" alt="{}" src="{}"{}>'
        )
        parts = (
            self._view.description,
            self._url(
                f"/_composeui/widget/{self.widget_id}/picture?version={_image_version(content)}"
            ),
            Markup("") if height is None else Html(' style="height: {}px"').format(int(height)),
        )
        if not self._can_enlarge:
            return image.format(self._root_attributes(oob=oob), *parts)
        # a figure, to hold the button enlarging it over the image
        return Html(
            '<figure {} class="flex flex-col gap-2">'
            '<div class="flex justify-end">{}</div>{}</figure>'
        ).format(
            self._root_attributes(oob=oob),
            self._enlarge_html(),
            image.format(Markup("data-enlarge-body"), *parts),
        )

    def picture(self, version: str) -> tuple[bytes, str] | None:
        """Get the image's content and media type; None unless it is still at `version`.

        Its address names its content, so a browser can keep it: an older version, or a
        file that changed, must not answer another image under that address.
        """
        content = image_content(self._view.image)
        if content is None or _image_version(content) != version:
            return None
        media_type = _image_media_type(content)
        return None if media_type is None else (content, media_type)


class MarkdownViewLike(ViewLike, Protocol):
    text: str
    max_height: int | None


class WebMarkdownRenderer(WebRenderer[MarkdownViewLike]):
    """Markdown as HTML, tables included, as Qt and Textual show them.

    Raw HTML is off: the text can't inject markup (and markdown-it refuses `javascript:`
    links).
    """

    _role = "markdown"

    def __init__(self, view: MarkdownViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(("text", "max_height"), self._mark_dirty))

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        parser = MarkdownIt("commonmark", {"html": False}).enable("table")
        # markup the parser escaped itself: the text's own HTML is off
        content = Markup(parser.render(self._view.text))  # noqa: S704
        height = self._view.max_height
        # capped, it scrolls the rest, with the keys too once it has the focus
        capped = (
            Markup()
            if height is None
            else Html(' style="{}; overflow-y: auto" tabindex="0"').format(max_height_style(height))
        )
        return Html('<div {} class="cui-markdown"{}>{}</div>').format(
            self._root_attributes(oob=oob), capped, content
        )


class ConsoleViewLike(ViewLike, Protocol):
    text: str
    max_lines: int
    line_count: int
    last_line: str
    ansi_colors: bool
    line_styles: Sequence[tuple[tuple[int, int, TextStyle], ...]]
    last_line_styles: Sequence[tuple[int, int, TextStyle]]
    lines: Sequence[str]
    texts: dict[str, str]
    export_filename: str
    height: int | None

    def tr(self, text: str) -> TranslatedText: ...


def _css_style(style: TextStyle) -> str:
    """Get the inline CSS of text in `style`: its colors are "#rrggbb", from the view."""
    declarations = []
    if style.foreground is not None:
        declarations.append(f"color:{style.foreground}")
    if style.background is not None:
        declarations.append(f"background-color:{style.background}")
    if style.is_bold:
        declarations.append("font-weight:bold")
    if style.is_italic:
        declarations.append("font-style:italic")
    if style.is_underlined:
        declarations.append("text-decoration:underline")
    return ";".join(declarations)


class WebConsoleRenderer(WebRenderer[ConsoleViewLike]):
    """The console's lines shown in a box, the line being written last; a change sends new ones.

    Each line is a ``<span>`` ended by its newline, in a ``<pre>``. New lines go before
    the line being written, which is swapped: the text the page holds stays as it is. The
    line being written says how many lines the view keeps shown (`data-kept`): the page's
    script drops the oldest past them, and keeps the box at its end as lines come, unless
    the user scrolled up (see `page.js`). The page numbers its lines as `shown_count`
    counts them, from `data-first-line`. Above the box, a button copies the text shown, in
    the page, which holds the lines the view shows; a link downloads the whole text
    (`text_file`, by the `/_composeui/widget/{id}/text` route). The search field finds in
    the page too, as `find_in_lines` does, and highlights the matches without changing the
    text; it stays as typed when the whole console is swapped (`hx-preserve`).

    `show_line`'s mark is a hidden element beside the box, which a change swaps alone: its
    line, as the page numbers them, none while the filter hides it, its level, and how many
    times the app showed a line. The page marks the line, and scrolls to it when that count
    changes, and once as it loads.
    """

    _role = "console"

    def __init__(self, view: ConsoleViewLike) -> None:
        super().__init__(view)
        #: how many of the view's lines had ended when the page last got them
        self._sent: int | None = None
        self._is_whole = True
        self._is_mark_sent = True
        self._refresh_dispatcher.update(
            {
                "max_lines": self._mark_dirty,
                "text": self._mark_dirty,
                "line_count": self._mark_added,
                "ansi_colors": self._mark_dirty,
                "line_filter": self._mark_dirty,
                "texts": self._mark_dirty,
                "height": self._mark_dirty,
                # the download's, read as it is asked for
                "export_filename": lambda _view, _rendered_object, _value: None,
                "mark": self._mark_shown,
            }
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        sent, self._sent = self._sent, self._view.line_count
        is_whole, self._is_whole = self._is_whole, False
        is_mark_sent, self._is_mark_sent = self._is_mark_sent, True
        # lines ended and dropped since the last update, never sent: the page's count of its
        # lines, which the mark and the search number them by, would miss them
        is_skipping = sent is not None and self._view.line_count - sent > len(self._view.lines)
        assert isinstance(self._view, ConsoleView)
        if oob and not is_whole and sent is not None and not is_skipping:
            lines, styles = shown_lines_after(self._view, sent)
            added = Html('<span hx-swap-oob="beforebegin:#{}-last">{}</span>').format(
                self.widget_id, self._lines_html(lines, styles)
            )
            # the line being written was marked: the filter may show it no longer, or now
            is_mark_moved = self._view.mark is not None and self._view.mark[0] >= sent
            mark = self._mark_html(oob=True) if is_mark_moved or not is_mark_sent else Markup()
            return (added if len(lines) > 0 else Markup()) + self._last_html(oob=True) + mark
        return Html(
            '<div {root_attributes} class="flex flex-col gap-2">'
            '<div class="flex flex-wrap items-center gap-1">'
            '<input type="search" id="{widget_id}-search" class="input input-xs w-48"'
            ' placeholder="{search}" aria-label="{search}" autocomplete="off" hx-preserve'
            ' data-console-search="{widget_id}-text" data-matches="{matches}"'
            ' data-no-match="{no_match}">'
            '<span class="text-sm" aria-live="polite" data-console-matches></span>'
            '<button type="button" class="btn btn-ghost btn-xs ml-auto"'
            ' aria-label="{copy}" data-copy-console="{widget_id}-text">'
            '<span class="cui-console-copy" aria-hidden="true">'
            "<span>{copy}</span><span>{copied}</span></span></button>"
            '<span class="sr-only" role="status" data-console-copy-status></span>'
            # a plain link: htmx can't start a download
            '<a class="btn btn-ghost btn-xs" href="{text_url}" download>{save}</a>{enlarge}</div>'
            '<pre id="{widget_id}-text" class="cui-console" data-console data-enlarge-body'
            ' data-first-line="{first_line}" tabindex="0"{height}>'
            "{lines}{last}</pre>{mark}</div>"
        ).format(
            # its own height, past the stylesheet's maximum
            height=Markup("")
            if self._view.height is None
            else Html(' style="height: {}px; max-height: none"').format(int(self._view.height)),
            root_attributes=self._root_attributes(oob=oob),
            widget_id=self.widget_id,
            text_url=self._resource_url(f"/_composeui/widget/{self.widget_id}/text"),
            save=self._view.texts.get("save", ""),
            enlarge=self._enlarge_html(),
            copy=self._view.texts.get("copy", ""),
            copied=self._view.texts.get("copied") or self._view.tr("Copied"),
            search=self._view.texts.get("search", ""),
            matches=self._view.texts.get("matches", ""),
            no_match=self._view.texts.get("no_match", ""),
            first_line=self._view.shown_count - len(self._view.shown_numbers),
            lines=self._lines_html(*shown_lines_after(self._view, self._view.first_line)),
            last=self._last_html(oob=False),
            mark=self._mark_html(oob=False),
        )

    def text_file(self) -> tuple[str, str]:
        """Get the download's name, and the text."""
        return self._view.export_filename, self._view.text

    def _lines_html(
        self, lines: Sequence[str], styles: Sequence[Sequence[tuple[int, int, TextStyle]]]
    ) -> Markup:
        return Markup("").join(
            Html("<span>{}\n</span>").format(self._styled_html(line, line_styles))
            for line, line_styles in zip(lines, styles)
        )

    def _last_html(self, *, oob: bool) -> Markup:
        """Render the line being written: its own swap when `oob`."""
        assert isinstance(self._view, ConsoleView)
        swap = Markup(' hx-swap-oob="true"') if oob else Markup()
        last = self._styled_html(*shown_last_line(self._view))
        return Html('<span id="{}-last"{} data-kept="{}">{}</span>').format(
            self.widget_id, swap, len(self._view.shown_numbers), last
        )

    def _mark_html(self, *, oob: bool) -> Markup:
        """Render the mark of `show_line`: its own swap when `oob`; empty without a mark shown."""
        view = self._view
        assert isinstance(view, ConsoleView)
        swap = Markup(' hx-swap-oob="true"') if oob else Markup()
        index = None if view.mark is None else shown_index(view, view.mark[0])
        if view.mark is None or index is None:
            return Html('<span id="{}-mark"{} hidden data-console-mark></span>').format(
                self.widget_id, swap
            )
        line = view.shown_count - len(view.shown_numbers) + index
        return Html(
            '<span id="{}-mark"{} hidden data-console-mark data-line="{}" data-level="{}"'
            ' data-shows="{}"></span>'
        ).format(self.widget_id, swap, line, view.mark[1].name.lower(), view._mark_shows)  # noqa: SLF001 (the view's count, for its renderers)

    def _styled_html(self, line: str, styles: Sequence[tuple[int, int, TextStyle]]) -> Markup:
        """Render a line's text, its styled parts in their styles if the view shows them."""
        if not self._view.ansi_colors:
            return Html("{}").format(line)
        parts: list[Markup] = []
        position = 0
        for start, end, style in styles:
            parts.append(Html("{}").format(line[position:start]))
            parts.append(
                Html('<span style="{}">{}</span>').format(_css_style(style), line[start:end])
            )
            position = end
        parts.append(Html("{}").format(line[position:]))
        return Markup("").join(parts)

    @override
    def _mark_dirty(self, view: ConsoleViewLike, rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)

    def _mark_shown(self, view: ConsoleViewLike, rendered_object: str, value: Any) -> None:
        self._is_mark_sent = False
        super()._mark_dirty(view, rendered_object, value)

    def _mark_added(self, view: ConsoleViewLike, rendered_object: str, value: Any) -> None:
        # the lines added, unless the whole console is to go
        super()._mark_dirty(view, rendered_object, value)


class LogViewLike(ViewLike, Protocol):
    log_message: str
    log_type: LogType


def _log_classes(log_type: LogType) -> str:
    """Get the color class of a log's text, in full for Tailwind to find."""
    if log_type is LogType.ERROR:
        return "text-error"
    if log_type is LogType.WARNING:
        return "text-warning"
    if log_type is LogType.INFO:
        return "text-info"
    assert_never(log_type)


#: a log's optional attributes, parts of its template
_HIDDEN: Final = Markup(" hidden")
_FORM_ERROR: Final = Markup(" data-form-error")
_NOTHING: Final = Markup()


class WebLogRenderer(WebRenderer[LogViewLike]):
    _role = "log"
    _is_row_part = True

    def __init__(self, view: LogViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "log_message": self._mark_dirty,
                "log_type": self._mark_dirty,
                # read by `run_validator`; its message shows through `log_message`
                "validator": self._ignore,
            }
        )
        if isinstance(view, FormRowView):
            # carried by the log, not the field: swapping a field being typed in would
            # reset its caret
            self._refresh_dispatcher["has_form_error"] = self._mark_dirty

    def _ignore(self, _view: LogViewLike, _rendered_object: object, _value: object) -> None:
        pass

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        # same as Qt/Textual: an empty log takes no room
        hidden = self._view.is_visible and self._view.log_message == ""
        # a check of the form failed on this row
        form_error = isinstance(self._view, FormRowView) and self._view.has_form_error
        # `pre-line`: `FormView.validate` joins its messages with newlines.
        # `data-log`, `data-form-error`: the page's script marks the field that the log describes
        # as invalid, and its stylesheet the text field or list just before the log. The optional
        # attributes are parts of the template: added to the root's `Markup`, each one escaped and
        # made a `Markup` again, a fifth of a hidden log's rendering
        return Html(
            '<p {attributes}{hidden}{form_error} aria-live="polite" data-log="{lower}"'
            ' class="text-sm whitespace-pre-line {LOG_CLASSES}">{log_message}</p>'
        ).format(
            attributes=self._root_attributes(oob=oob),
            hidden=_HIDDEN if hidden else _NOTHING,
            form_error=_FORM_ERROR if form_error else _NOTHING,
            lower=self._view.log_type.name.lower(),
            LOG_CLASSES=_log_classes(self._view.log_type),
            log_message=self._view.log_message,
        )


#: seconds a status bar waits past its message's timeout before fetching itself again
_AUTO_CLEAR_MARGIN = 0.25


def _fetch_after(widget_id: str, timeout: float) -> Markup:
    """Get the attributes that fetch the fragment `widget_id` again once `timeout` has passed."""
    # margin: the browser's delay starts after the server's timer did, but not by much
    delay_ms = round((timeout + _AUTO_CLEAR_MARGIN) * 1000)
    return Html(
        ' hx-get="/_composeui/widget/{}" hx-trigger="load delay:{}ms" hx-swap="outerHTML"'
    ).format(widget_id, delay_ms)


def _notification_classes(log_type: LogType) -> str:
    """Get the color class of a notification, in full for Tailwind to find."""
    if log_type is LogType.ERROR:
        return "alert-error"
    if log_type is LogType.WARNING:
        return "alert-warning"
    if log_type is LogType.INFO:
        return "alert-info"
    assert_never(log_type)


#: the permissions that the page reports, by their names in `data-permission`
_PERMISSIONS: Final[dict[str, NotificationPermission]] = {
    permission.value: permission for permission in NotificationPermission
}


class WebNotificationBarRenderer(WebRenderer[NotificationBar]):
    """A message above the page's card, kept in view below the header, with a close button."""

    _role = "notification_bar"

    def __init__(self, view: NotificationBar) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "message",
                    "kind",
                    "timeout",
                    "close_text",
                    "title",
                    "system_message",
                    "system_number",
                    "permission",
                    "permission_asks",
                ),
                self._mark_dirty,
            )
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        attributes = self._root_attributes(oob=oob)
        if self._view.is_visible and self._view.message == "":
            attributes += " hidden"  # as on Qt and Textual: an empty bar takes no room
        # an alert is read out as it comes, a status when the reader is idle
        role = "status" if self._view.kind == LogType.INFO else "alert"
        # what `page.js` gives the browser's notifications: it sends a message whose system
        # number is new to it, also once the bar no longer shows it, and asks the permission
        # at a new count of asks
        attributes += Html(
            ' data-system="{}" data-title="{}" data-body="{}" data-permission="{}" data-asks="{}"'
        ).format(
            self._view.system_number,
            self._view.title,
            self._view.system_message,
            self._view.permission.value,
            self._view.permission_asks,
        )
        # `number`: a close of a message replaced since comes too late (`dismiss`)
        return Html(
            '<div {attributes} role="{role}"{auto_clear}'
            ' class="alert alert-soft {kind} sticky top-16 z-10 mb-4 flex justify-between text-sm">'
            '<span class="whitespace-pre-line">{message}</span>'
            '<button id="{widget_id}-close" type="button" class="btn btn-ghost btn-xs btn-circle"'
            ' aria-label="{close}" title="{close}" hx-post="/_composeui/widget/{widget_id}"'
            """ hx-vals='{{"event": "close", "number": "{number}"}}' hx-swap="none"{disabled}>"""
            "{icon}</button></div>"
        ).format(
            attributes=attributes,
            role=role,
            auto_clear=self._auto_clear_attributes(),
            kind=_notification_classes(self._view.kind),
            message=self._view.message,
            close=self._view.close_text,
            widget_id=self.widget_id,
            number=self._view.number,
            # the server refuses a close then (`takes_events`): the page says so
            disabled="" if self.is_enabled else Markup(" disabled"),
            icon=_icon("x"),
        )

    def _auto_clear_attributes(self) -> Markup:
        """Fetch the bar again once an information has timed out, as the status bar does."""
        if self._view.message == "" or self._view.kind != LogType.INFO or self._view.timeout <= 0:
            return Markup()
        return _fetch_after(self.widget_id, self._view.timeout)

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "permission" and form.get("value") in _PERMISSIONS:
            self._view.report_permission(_PERMISSIONS[form["value"]])
            return
        number = form.get("number", "")
        if event != "close" or not is_index(number):
            super().dispatch(event, form)
        self._view.dismiss(int(number))


class WebStatusZonesRenderer(WebRenderer[StatusZones]):
    """The zones side by side, which the main renderer draws in a line with the status bar.

    Apart from the bar: a message swaps the bar alone, and a screen reader, which reads out
    the bar's changes, doesn't read a duration at each second.
    """

    _role = "status_zones"

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        return Html(
            '<div {} class="status-zones ml-auto flex flex-wrap items-center gap-x-4">{}</div>'
        ).format(
            self._root_attributes(oob=oob),
            Markup("").join(
                _view_html(view) for view in self._view.children_views if _is_shown(view)
            ),
        )


class WebStatusBarRenderer(WebRenderer[StatusBar]):
    _role = "status_bar"

    def __init__(self, view: StatusBar) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "message": self._mark_dirty,
                "timeout": self._mark_dirty,
            }
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        # docked like Qt/Textual's status bar; an empty message leaves a quiet empty line
        return Html(
            "<footer {root_attributes}{auto_clear_attributes}"
            ' role="status" aria-live="polite"'
            ' class="status-bar fixed inset-x-0 bottom-0 z-20 flex min-h-9 items-center gap-2'
            ' border-t border-base-300 px-4 text-sm">'
            "{message}"
            "</footer>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            auto_clear_attributes=self._auto_clear_attributes(),
            message=self._view.message,
        )

    def _auto_clear_attributes(self) -> Markup:
        """Fetch the bar again once its message has timed out.

        `show_message`'s timer clears the message on the server outside any request,
        so no response ever tells the browser. Instead, a bar showing a message asks
        for its own current state once, just after `timeout`; by then the timer has
        cleared it. A message that was replaced or re-shown meanwhile comes back with
        its own fresh delay, so a stale fetch is harmless.
        """
        if self._view.message == "" or self._view.timeout <= 0:
            return Markup()
        return _fetch_after(self.widget_id, self._view.timeout)
