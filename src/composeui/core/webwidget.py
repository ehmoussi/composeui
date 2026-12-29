"""A widget, or a table's cells, that a script of the app or of a package draws on the web page.

Give a `WebWidget` to `define_view` to show a view on the web with your own JavaScript. The
script gets the view's fields, changes the fields that the view lets it change
(`JS_TWO_WAY`), and emits the signals that the view lets it emit (`JS_EVENT`). It places the
views of ComposeUI that the view holds in its fields.
Give a `WebCell` to `Column.web` to draw the cells of a table's column.
See "Writing a JavaScript widget" in the user guide.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Final

import attrs
from typing_extensions import override

from composeui.core._files import folder_file
from composeui.core.registry import add_web_widget

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["JS_EVENT", "JS_TWO_WAY", "PageNeeds", "WebCell", "WebWidget"]

#: Field metadata key for a field that the script of a `WebWidget` can change: True. The view
#: needs a signal named after the field, such as ``value_changed`` for ``value``, which emits
#: the new value
JS_TWO_WAY: Final = "js_two_way"
#: Field metadata key for a signal that the script of a `WebWidget` can emit, such as for a click:
#: True. The signal has no argument, or one, whose type the server checks
JS_EVENT: Final = "js_event"

#: the files that the page may load of a widget's folder: scripts and what they use. Not a page
#: (.html), which would run outside the app's own
WIDGET_SUFFIXES: Final = frozenset(
    {".js", ".mjs", ".css", ".json", ".map", ".woff2", ".woff", ".ttf", ".otf"}
    | {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
)


def _names(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(names)


#: a site that the page's policy can name: no path, nor what would end the policy's directive.
#: `*` alone names every site, and `*.` before a name those under it
_SITE = re.compile(r"(?P<scheme>[a-z]+)://(\*|(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)*)(:[0-9]{1,5})?")


def _checked_sites(sites: Iterable[str], schemes: tuple[str, ...]) -> tuple[str, ...]:
    """Get each site once; raise unless it is one, whose address starts with one of `schemes`."""
    if isinstance(sites, str):
        msg = f"{sites!r} is a text: give a list of sites, such as [{sites!r}]"
        raise TypeError(msg)
    found = []
    for given in sites:
        site = given.lower()
        site = site.removesuffix("/")
        match = _SITE.fullmatch(site)
        if match is None or match["scheme"] not in schemes:
            msg = (
                f"{given!r} isn't a site: give its address without a path, such as"
                " 'https://tiles.example.org'"
            )
            raise ValueError(msg)
        found.append(site)
    return tuple(dict.fromkeys(found))


def _sites(sites: Iterable[str]) -> tuple[str, ...]:
    return _checked_sites(sites, ("https", "http"))


def _data_sites(sites: Iterable[str]) -> tuple[str, ...]:
    return _checked_sites(sites, ("https", "http", "wss", "ws"))


#: not a converter: "False", as a settings file gives it, would open the page
_IS_BOOL = attrs.validators.instance_of(bool)


@attrs.frozen(kw_only=True)
class PageNeeds:
    """What a script needs that the page refuses by default, such as images of another site.

    A `WebWidget`, or the web renderer of a package, says what its scripts need. The app agrees
    with the same in `WebSettings.page_needs`. A site is an address without a path, such as
    ``"https://tiles.example.org"``. ``"https://*.example.org"`` names every site under
    ``example.org``. The app agrees to each site as the widget writes it. What the app agrees to
    holds for the whole page, not for one widget. A `MapView` with a `TileServer` needs its
    `site` in `data_from`.
    """

    #: the sites whose images the page can show
    images_from: tuple[str, ...] = attrs.field(default=(), converter=_sites)
    #: the sites that a script can ask for data, such as with ``fetch``, or ``wss://`` for a
    #: WebSocket. A script can also send them what it reads in the page
    data_from: tuple[str, ...] = attrs.field(default=(), converter=_data_sites)
    #: the sites whose scripts the page can run. They can do all that the app's own can
    scripts_from: tuple[str, ...] = attrs.field(default=(), converter=_sites)
    #: the sites whose stylesheets the page can use
    styles_from: tuple[str, ...] = attrs.field(default=(), converter=_sites)
    #: the sites whose fonts the page can use
    fonts_from: tuple[str, ...] = attrs.field(default=(), converter=_sites)
    #: the sites whose pages a script can show in a frame
    frames_from: tuple[str, ...] = attrs.field(default=(), converter=_sites)
    #: a script can run WebAssembly
    webassembly: bool = attrs.field(default=False, validator=_IS_BOOL)
    #: a script can run a text as code, with ``eval`` or ``new Function``. A text that got past
    #: a script's checks could then run too. The browser then runs WebAssembly too, but a widget
    #: that needs `webassembly` still needs the app to agree to it
    eval: bool = attrs.field(default=False, validator=_IS_BOOL)
    #: a script can start a worker from code that it makes (a ``blob:`` address). A worker from a
    #: file of the widget's folder needs nothing
    workers: bool = attrs.field(default=False, validator=_IS_BOOL)


#: a script that needs nothing more than the page allows, or an app that agreed to nothing
NO_NEEDS: Final = PageNeeds()


def _combined(
    first: PageNeeds,
    second: PageNeeds,
    sites: Callable[[tuple[str, ...], tuple[str, ...]], tuple[str, ...]],
    flag: Callable[[bool, bool], bool],
) -> PageNeeds:
    values: dict[str, Any] = {}
    for field in attrs.fields(PageNeeds):
        one, other = getattr(first, field.name), getattr(second, field.name)
        values[field.name] = flag(one, other) if isinstance(one, bool) else sites(one, other)
    return PageNeeds(**values)


def missing_needs(needs: PageNeeds, agreed: PageNeeds) -> PageNeeds:
    """Get the part of `needs` that `agreed` doesn't hold."""
    return _combined(
        needs,
        agreed,
        lambda wanted, given: tuple(site for site in wanted if site not in given),
        lambda wanted, given: wanted and not given,
    )


def joined_needs(first: PageNeeds, second: PageNeeds) -> PageNeeds:
    """Get what either of the two holds."""
    return _combined(
        first, second, lambda one, other: (*one, *other), lambda one, other: one or other
    )


def needs_code(needs: PageNeeds) -> str:
    """Write `needs` as an app's code does, without what it leaves out."""
    values = {field.name: getattr(needs, field.name) for field in attrs.fields(PageNeeds)}
    arguments = [
        f"{name}={list(value) if isinstance(value, tuple) else value}"
        for name, value in values.items()
        if value
    ]
    return f"cui.PageNeeds({', '.join(arguments)})"


def _resolved(folder: str | Path) -> Path:
    return Path(folder).resolve()


def check_files(folder: Path, scripts: tuple[str, ...], stylesheets: tuple[str, ...]) -> None:
    """Raise `ValueError` unless `folder` holds each of the files, of its kind."""
    for name, suffixes in (
        *((script, frozenset({".js", ".mjs"})) for script in scripts),
        *((stylesheet, frozenset({".css"})) for stylesheet in stylesheets),
    ):
        if folder_file(folder, name, suffixes) is None:
            kinds = " or ".join(sorted(suffixes))
            msg = f"{name!r} isn't a {kinds} file of the widget's folder {folder}"
            raise ValueError(msg)


@attrs.frozen(kw_only=True)
class WebWidget:
    """The script that draws a view on the web, and the files that the script uses.

    Raise `ValueError` when the folder doesn't hold the script or a stylesheet.
    """

    #: the folder whose scripts, styles, JSON, fonts and images the page can load. Anyone who
    #: reaches the server can read them: keep nothing else in it
    folder: Path = attrs.field(converter=_resolved)
    #: the script, by its path in `folder`: a JavaScript module that exports ``mount``
    script: str
    #: the stylesheets that the page loads before it draws the widget, by their path in `folder`
    stylesheets: tuple[str, ...] = attrs.field(default=(), converter=_names)
    #: what the script needs that the page refuses by default. The page draws the widget only once
    #: the app agrees to all of it (`WebSettings.page_needs`)
    needs: PageNeeds = attrs.field(factory=PageNeeds)

    def __attrs_post_init__(self) -> None:
        check_files(self.folder, (self.script,), self.stylesheets)


@attrs.frozen
class WebCell(WebWidget):
    """The script that draws the cells of a table's column on the web, such as a small curve.

    Give it to `Column.web`. `key` names it as a view's ``renderer_key`` does: a name with a dot,
    which starts with the package's name in a package. The other arguments are those of
    `WebWidget`. Raise `ValueError` for a key without a dot, and when a view, or a cell of another
    folder, already has the key.
    """

    key: str

    @override
    def __attrs_post_init__(self) -> None:
        super().__attrs_post_init__()
        # its folder: a cell made again, as a reload does, replaces the one before
        add_web_widget(self.key, self, f"the WebCell of {self.folder}")


def check_web_widget(
    cls: type[Any], two_way: list[str], events: list[str], signals: set[str]
) -> None:
    """Raise `TypeError` unless the script of the view `cls` can use its fields.

    `two_way` names the fields that the script changes, `events` those that it emits, and
    `signals` those that hold a signal.
    """
    for name in (*two_way, *events):
        if name.startswith("_"):
            msg = f"{cls.__name__}.{name} is private: the page never gets it, nor changes it"
            raise TypeError(msg)
    for name in events:
        if name not in signals:
            msg = f"{cls.__name__}.{name} is JS_EVENT, but isn't a signal"
            raise TypeError(msg)
    for name in two_way:
        if f"{name}_changed" not in signals:
            msg = (
                f"{cls.__name__}.{name} is JS_TWO_WAY: add the signal {name}_changed, which tells"
                " the app the values that the page sets"
            )
            raise TypeError(msg)
