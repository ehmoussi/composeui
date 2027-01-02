from __future__ import annotations

import enum
import hashlib
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING, Final

from markupsafe import Markup, escape

from composeui import __version__
from composeui.core._views.files import MAX_DROP_ENTRIES
from composeui.core.backend import FOLLOW_SECONDS
from composeui.core.translation import T
from composeui.webcore.markup import Html
from composeui.webcore.push import wants_stream
from composeui.webcore.rendertarget import TAB_QUERY
from composeui.webcore.staticfiles import static_digest
from composeui.webcore.uploads import MAX_UPLOAD_FILES

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core.jobs import Jobs

_STATIC = Path(__file__).parent / "static"


def _static_url(name: str) -> str:
    """Get the address of a static file, naming its content.

    A new version of the file has a new address. So a browser never keeps using a copy it
    cached of an older one (e.g. a stylesheet without the classes a new page uses).
    """
    return f"/_composeui/static/{name}?v={static_digest((_STATIC / name).read_bytes())}"


#: the start of each page: its language, title and icon. No `data-theme`: daisyUI then
#: follows the browser's light/dark preference
_PAGE_START = """<!DOCTYPE html>
<html lang="$language">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>$title</title>
$icon_link
"""

_PAGE = Template(
    _PAGE_START
    + """<!-- no copies of past pages: going back or forward reloads the page from the server,
     whose state they would contradict, at the address of a page of the app. No style of
     htmx's own. A swap settles at once: by default, htmx binds what it swapped in 1 ms later,
     and a click before is lost. No time limit: a large file, or a callback, can take more than
     htmx's 60 s. No other prefix than `hx-`: htmx would look for each `data-hx-` attribute too.
     The page's script is the one extension. -->
<meta name="htmx-config" content='{"history": "reload", "includeIndicatorCSS": false,
  "defaultSettleDelay": 0, "defaultTimeout": 0, "prefix": "", "extensions": "composeui, sse"}' />
<script src="$htmx_url"></script>
<!-- built from css/app.css by `make css`: no CDN, so the page works offline -->
<link href="$css_url" rel="stylesheet" type="text/css" />
$style_links<script src="$page_url" data-uplot="$uplot_url" data-cally="$cally_url"
  data-deckgl="$deckgl_url" data-charts="$charts_url" data-maps="$maps_url"
  data-countries="$countries_url"
  data-three="$three_url" data-scenes="$scenes_url" data-meshes="$meshes_url"
  data-widgets="$widgets_url" data-sse="$sse_url"></script>
<script src="$tables_url"></script>
</head>

<body class="bg-base-100 min-h-screen"$max_upload_attribute
  data-max-upload-files="$max_upload_files" data-max-drop-entries="$max_drop_entries"
  data-session="$session_tag"$tab_attribute
  data-version="$version">
<div id="app">
$content
</div>
$page_marker
$pollers
$downloads
$notices
<form id="$save_form" method="post" action="/_composeui/state/download" hidden>
<input type="hidden" name="page" autocomplete="off">
<input type="hidden" name="post" autocomplete="off">
<input type="hidden" name="$session_field" value="$session_tag" autocomplete="off">$tab_field</form>
</body>

</html>
"""
)


#: read once: the files only change with a new version of the package
_STATIC_URLS = {
    # htmx 4.0.2 (https://github.com/bigskysoftware/htmx); `make web-deps` updates these files
    "htmx_url": _static_url("htmx.min.js"),
    # Tailwind and daisyUI 5.7.47 classes, daisyUI's license in daisyui.LICENSE
    "css_url": _static_url("app.css"),
    # a file, not inline: a policy can then allow the page's own scripts by address
    "page_url": _static_url("page.js"),
    # the tables' script, after the page's; those of the charts, the maps and the meshes,
    # which the page's loads with their libraries
    "tables_url": _static_url("tables.js"),
    "charts_url": _static_url("charts.js"),
    "maps_url": _static_url("maps.js"),
    # Natural Earth 5.1.2 (https://www.naturalearthdata.com/), in the public domain, made by
    # scripts/countries.py
    "countries_url": _static_url("countries.json"),
    # the 3D scene that the mesh views draw in
    "scenes_url": _static_url("scenes.js"),
    "meshes_url": _static_url("meshes.js"),
    # the one that calls the scripts of the app's own widgets, once the page shows one
    "widgets_url": _static_url("widgets.js"),
    # uPlot 1.6.32 (https://github.com/leeoniya/uPlot), its stylesheet in css/uPlot.min.css,
    # its license in uPlot.LICENSE
    # the htmx extension of the page's stream (`push.py`), only once the page opens one
    "sse_url": _static_url("hx-sse.min.js"),
    "uplot_url": _static_url("uPlot.iife.min.js"),
    # Cally 0.9.2 (https://github.com/WickyNilliams/cally), styled by daisyUI's `cally`
    "cally_url": _static_url("cally.js"),
    # deck.gl 9.2.6 (https://github.com/visgl/deck.gl), its license in deckgl.LICENSE
    "deckgl_url": _static_url("deckgl.min.js"),
    # three.js 0.188.0 (https://github.com/mrdoob/three.js), its license in three.LICENSE: the
    # parts that scenes.js names, bundled by `make web-deps` (js/three.js)
    "three_url": _static_url("three.min.js"),
}


#: what the page's own dialog says during a long Open or Save (`file_progress`)
OPENING_TEXT = T("Opening {name}…")
SAVING_TEXT = T("Saving the study…")
CANCEL_TEXT = T("Cancel")
CLOSE_TEXT = T("Close")

#: a page without stylesheets of the app's
NO_LINKS: Final = Markup()
#: a page that says nothing once reloaded (`get_page`)
NO_NOTICE: Final = Markup()


def file_progress(translate: Callable[[str], str], *, oob: bool = False) -> Markup:
    """Get the dialog that the page shows during a long Open or Save, hidden.

    `page.js` shows a copy, with one of the two texts: the server can't, as its answer comes
    once the work is over. With `oob`, swapped in, as the language changes.
    """
    return Html(
        '<div id="cui-file-progress" data-opening="{opening}" data-saving="{saving}" hidden{swap}>'
        '<dialog class="modal" data-cui="file_progress" data-keep-open>'
        '<div class="modal-box flex flex-col gap-4" tabindex="-1" autofocus>'
        '<p role="status"></p><progress class="progress progress-primary w-full"></progress>'
        '<div class="modal-action"><button type="button" class="btn" data-stop>{cancel}</button>'
        '<button type="button" class="btn" data-leave>{close}</button></div>'
        "</div></dialog></div>"
    ).format(
        opening=translate(OPENING_TEXT),
        saving=translate(SAVING_TEXT),
        cancel=translate(CANCEL_TEXT),
        close=translate(CLOSE_TEXT),
        swap=Markup(' hx-swap-oob="true"') if oob else "",
    )


def page_marker(language: str, title: str, *, oob: bool = False) -> Markup:
    """Get the element telling the page's script its `<html lang>` and `<title>`."""
    swap = Markup(' hx-swap-oob="true"') if oob else Markup()
    return Html('<div id="cui-page" data-language="{}" data-title="{}"{} hidden></div>').format(
        language, title, swap
    )


#: id of the form Save and Save As post, their button naming the action (`trigger`); the
#: page sets its `page` and `post` fields, its order among the page's posts (`order.py`)
SAVE_FORM_ID = "cui-save"


#: the header in which the page's htmx requests name the session that served it
SESSION_TAG_HEADER = "X-ComposeUI-Session"
#: the same, as a field of the form that Save and Save As post: no headers
SESSION_TAG_FIELD = "session"
#: the header in which the page's requests name its tab's session, with a session per tab
#: (`RenderTarget.tab`); a request without headers names it in its address (`TAB_QUERY`)
TAB_HEADER = "X-ComposeUI-Tab"


#: the header in which the page's requests name the version of ComposeUI that served it
VERSION_HEADER = "X-ComposeUI-Version"
#: the header of a reload (``HX-Refresh``) that says the page is out of date: its next
#: request gets one again, so the page can put it off while Save is pressed
STALE_HEADER = "X-ComposeUI-Stale"
#: the header of an answer that sends a page again where it went as it ended its session, such as
#: by Exit: a page that followed one follows another only after a while, for an action of the user
#: or once a request failed (`page.js`)
LEFT_HEADER = "X-ComposeUI-Left"
#: the header of each 404 of the app. One without it comes from a proxy whose server is gone, such
#: as Traefik once the app's container stopped: the page says that the server doesn't answer
NOT_FOUND_HEADER = "X-ComposeUI-Not-Found"
#: the header of a reload (``HX-Refresh``) that says why, a `ReloadReason`: the reloaded page
#: says so (`page.js`). A reload that loses nothing, such as a ``--reload`` server's, has none.
RELOADED_HEADER = "X-ComposeUI-Reloaded"
#: the header of an answer of fragments: its number among those of its page, which shows them
#: in this order (`page.js`)
ANSWER_HEADER = "X-ComposeUI-Answer"


class ReloadReason(enum.Enum):
    """Why the server reloads a page whose request it couldn't answer (`RELOADED_HEADER`)."""

    #: the page's session is gone: e.g. a restart without `session_folder`, or `session_ttl`
    ENDED = "ended"
    #: the session lives on, but another page shows it: e.g. woken from the disk
    OUTDATED = "outdated"
    #: an older version of ComposeUI served the page (`webcore/stale.py`)
    UPDATED = "updated"


#: the start of the name of the cookie that Save's file sets, followed by its page's id
#: (`order.PAGE_FIELD`), and holding its post's number: the page then knows that Save's
#: answer came, which no event of the browser says of a download
SAVED_COOKIE = "cui-saved-"
#: that version, as the page names it: a digest, of which only equality matters
PAGE_VERSION: Final = hashlib.sha256(__version__.encode()).hexdigest()[:16]


_NOTICE_PAGE = Template(
    _PAGE_START
    + """<link href="$css_url" rel="stylesheet" type="text/css" />
$style_links</head>

<body class="bg-base-100 min-h-screen">
$content
</body>

</html>
"""
)

#: the page that a browser gets before its first session: `page.js` keeps the browser's time
#: zone in a cookie, then loads the address again (`timezone.py`). Without scripts, or
#: cookies, it goes on without the time zone, at an address that says so
_TIME_ZONE_PAGE = Template(
    _PAGE_START
    + """<!-- nothing to see, but not a white page before a dark one -->
<meta name="color-scheme" content="light dark" />
<script src="$page_url" data-without-time-zone="$without_url"></script>
<noscript><meta http-equiv="refresh" content="0;url=$without_url" /></noscript>
</head>

<body></body>

</html>
"""
)


def get_time_zone_page(title: str, language: str, *, icon: str | None, without_url: str) -> str:
    """Get the page that asks the browser for its time zone, then loads the app.

    `without_url` is the address of the app for a browser that can't give it.
    """
    return _TIME_ZONE_PAGE.substitute(
        {
            "title": escape(title),
            "icon_link": Html('<link rel="icon" href="{}" />').format(icon) if icon else "",
            "language": escape(language),
            "page_url": _STATIC_URLS["page_url"],
            "without_url": escape(without_url),
        }
    )


# a circle with "!" in it (Lucide's "circle-alert")
_NOTICE_ICON = Markup(
    '<svg class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/>'
    '<line x1="12" x2="12.01" y1="16" y2="16"/></svg>'
)


def get_notice_page(  # noqa: PLR0913 (each is a part of the page)
    title: str,
    language: str,
    *,
    heading: str,
    message: str,
    link: str,
    link_text: str,
    icon: str | None = None,
    style_links: Markup = NO_LINKS,
) -> str:
    """Get a page that tells the user what happened, with a link back to the app at `link`.

    It looks like the app's page: its title, its icon at the address `icon`, ComposeUI's
    stylesheet and the app's of `style_links`. It has no script.
    """
    content = Html(
        '<main data-cui="notice" class="mx-auto flex min-h-screen max-w-md items-center px-4">'
        '<div role="alert" class="card w-full border border-base-300 bg-base-100">'
        '<div class="card-body gap-4">'
        '<div class="flex items-center gap-3">'
        '<span class="flex size-9 shrink-0 items-center justify-center rounded-full'
        ' bg-warning/15 text-warning">{icon}</span>'
        '<h1 class="card-title text-lg">{heading}</h1></div>'
        '<p class="text-base-content/70">{message}</p>'
        '<div class="card-actions justify-end">'
        '<a class="btn btn-primary" href="{link}">{link_text}</a></div>'
        "</div></div></main>"
    ).format(icon=_NOTICE_ICON, heading=heading, message=message, link=link, link_text=link_text)
    return _NOTICE_PAGE.substitute(
        {
            "title": escape(title),
            "icon_link": Html('<link rel="icon" href="{}" />').format(icon) if icon else "",
            "language": escape(language),
            "css_url": _STATIC_URLS["css_url"],
            "style_links": style_links,
            "content": content,
        }
    )


#: milliseconds the page waits, while its session follows other sessions' changes, such as
#: a shared database's writes, before asking for them
FOLLOW_POLL_MS = round(FOLLOW_SECONDS * 1000)

#: the most milliseconds that a browser's timer waits: it runs a longer one at once
_MOST_POLL_MS = 2**31 - 1

#: the query of the poller's fetch while it only follows other sessions (`follows_only`)
FOLLOW_QUERY = "follow"


def jobs_poll_delay(jobs: Jobs) -> int | None:
    """Get the milliseconds the jobs' poller waits before its next fetch, or None for none.

    The shortest wait that a job or a task needs: a running job's `DisplayDelay`, from the start of
    the user's last job, or less just after its cancel. For a repeating task that only waits for
    its next run, its `every`, or the `longest` of its `DisplayDelay` if that is longer. At most
    `FOLLOW_POLL_MS` while other sessions' changes reach this one (`Jobs.follows_others`).
    """
    waits = [round(min(wait * 1000, _MOST_POLL_MS)) for wait in jobs._display_waits()]  # noqa: SLF001 (the poller follows the jobs)
    if jobs.follows_others:
        waits.append(FOLLOW_POLL_MS)
    return min(waits, default=None)


def follows_only(jobs: Jobs) -> bool:
    """Tell whether the poller only asks for other sessions' changes: no job nor task waits.

    Such a fetch isn't the user's: it neither wakes the session nor keeps it, unless
    `MainView.keeps_live` says so (`jobs_poll`).
    """
    return not jobs.is_running and jobs.repeat_every is None and jobs.follows_others


def jobs_poller(jobs: Jobs, *, oob: bool = False) -> Markup:
    """Get the element asking the server for what the jobs changed, while they run.

    No response carries what a job's result changes (see `RenderTarget.pending`), nor what another
    session's change does. While the main view's jobs run, a task repeats, or other sessions'
    changes reach it, this element fetches itself after `jobs_poll_delay`, or once the page's
    stream says so (`push.py`), which brings the changes along, until it comes back without a
    fetch once they are over.
    """
    swap = Markup(' hx-swap-oob="true"') if oob else Markup()
    delay_ms = jobs_poll_delay(jobs)
    url = "/_composeui/jobs" + (f"?{FOLLOW_QUERY}" if follows_only(jobs) else "")
    # the page then opens a stream, which says when to ask, in place of this wait (`push.py`)
    stream = Markup(" data-stream") if wants_stream(jobs) else Markup()
    poll = (
        Html(' hx-get="{}" hx-trigger="load delay:{}ms" hx-swap="outerHTML"{}').format(
            url, delay_ms, stream
        )
        if delay_ms is not None
        else Markup()
    )
    return Html('<div id="cui-jobs"{}{} hidden></div>').format(poll, swap)


def follow_stopped_notice(message: str, link: str, link_text: str) -> Markup:
    """Get the jobs' poller that no longer asks, saying `message`, with a link to `link`.

    Visible, in a corner: the page stopped showing other sessions' changes without the user.
    """
    return Html(
        '<div id="cui-jobs" class="toast toast-end z-50">'
        '<div role="status" class="alert alert-info alert-soft text-sm">'
        '<span>{}</span><a class="link" href="{}">{}</a></div></div>'
    ).format(message, link, link_text)


#: milliseconds between two asks, in a page of a ``--reload`` server, whether it restarted
RELOAD_POLL_MS = 1000


def reload_poller(instance: str | None) -> Markup:
    """Get the element asking a ``--reload`` server whether it restarted; none without.

    It asks every `RELOAD_POLL_MS`, naming `instance`, the server's process that served
    the page. Another process answers with ``HX-Refresh``: the page reloads, with the
    changed code and its session restored. An ask that fails while the server restarts is
    asked again.
    """
    if instance is None:
        return Markup()
    return Html(
        '<div id="cui-reload" hx-get="/_composeui/reload?instance={}" hx-trigger="every {}ms"'
        ' hx-swap="none" hidden></div>'
    ).format(instance, RELOAD_POLL_MS)


def get_page(  # noqa: PLR0913 (each is a part of the page)
    title: str,
    content: Markup,
    language: str,
    *,
    pollers: Markup,
    max_upload_size: int | None,
    session_tag: str = "",
    tab: str | None = None,
    icon: str | None = None,
    downloads: str = "",
    style_links: Markup = NO_LINKS,
    notices: Markup = NO_NOTICE,
) -> str:
    """Get the app's page showing `content`, with the browser tab's `icon` at its address.

    `pollers` are the elements asking the server for news: `jobs_poller`'s, and
    `reload_poller`'s. The page's script sends no files larger than `max_upload_size`
    together (None: no limit), nor more than `MAX_UPLOAD_FILES` at once, reads no more than
    `MAX_DROP_ENTRIES` entries of a folder dropped, and sends `session_tag` with its requests
    (`SESSION_TAG_HEADER`, or Save's `SESSION_TAG_FIELD`). With a session per tab, they
    name its `tab` too (`TAB_HEADER`, or Save's `TAB_QUERY` field).
    `downloads` names the files the page fetches (`downloads.downloads_marker`), and
    `style_links` the app's stylesheets, after ComposeUI's (`style.StyleFiles`).
    `notices` holds what the page can say, hidden: once reloaded for a `ReloadReason`
    (`reloaded_notice`), and when the server doesn't answer a post
    or the page's own asks (`connection_notice`).
    """
    return _PAGE.substitute(
        {
            "title": escape(title),
            "icon_link": Html('<link rel="icon" href="{}" />').format(icon) if icon else "",
            "content": content,
            "language": escape(language),
            "page_marker": page_marker(language, title),
            "pollers": pollers,
            "downloads": downloads,
            "style_links": style_links,
            "notices": notices,
            "max_upload_attribute": Markup()
            if max_upload_size is None
            else Html(' data-max-upload="{}"').format(max_upload_size),
            "max_upload_files": MAX_UPLOAD_FILES,
            "max_drop_entries": MAX_DROP_ENTRIES,
            "session_tag": escape(session_tag),
            "session_field": SESSION_TAG_FIELD,
            "tab_attribute": Markup("")
            if tab is None
            else Html(' data-session-tab="{}"').format(tab),
            "tab_field": Markup("")
            if tab is None
            else Html('<input type="hidden" name="{}" value="{}" autocomplete="off">').format(
                TAB_QUERY, tab
            ),
            "save_form": SAVE_FORM_ID,
            "version": PAGE_VERSION,
            **_STATIC_URLS,
        }
    )
