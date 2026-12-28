"""Map abstract renderer keys to each backend's concrete renderer classes.

Adding a backend means adding one `RendererType` member here, with its extra, one
``RENDERERS`` mapping in the backend's renderers module, and
``APPLICATION``/``MODEL_APPLICATION`` in its application module.

A package outside ComposeUI adds renderers with an entry point of the ``composeui.renderers``
group per backend: its name is the backend (``qt``, ``textual`` or ``web``) and its object
a mapping like ``RENDERERS``. Each key starts with the package's name, such as
``composeui_cad.geometry``: a backend loads a package's renderers only to look for a key of
that package that it doesn't have itself.

A view that a script draws on the web (`composeui.core.webwidget`) needs no web renderer: the
backend shows it with its own renderer of such views, `WEB_WIDGET_KEY`.
"""

from __future__ import annotations

import enum
import functools
import importlib
import importlib.metadata
import logging
import re
from threading import Lock
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Mapping
    from importlib.metadata import EntryPoint

    from composeui.core.renderer import Renderer
    from composeui.core.webwidget import WebWidget

__all__ = ["Backend", "RendererType", "create_renderer"]

#: the group of the entry points by which a package adds renderers to a backend
RENDERERS_GROUP = "composeui.renderers"
#: the web backend's renderer of each view that a script draws (`add_web_widget`)
WEB_WIDGET_KEY = "web_widget"
#: a key of such a view, which is also a part of its files' address
_WEB_WIDGET_KEY_PATTERN = re.compile(r"\w[\w-]*(\.\w[\w-]*)+", re.ASCII)


class Backend(NamedTuple):
    """A backend's modules, by dotted path: none is imported until the backend is used."""

    #: exposes the ``RENDERERS`` mapping
    renderers: str
    #: exposes ``APPLICATION`` and ``MODEL_APPLICATION``, the backend's application classes
    applications: str
    #: the package's extra that installs what the backend imports, e.g. ``"web"``
    extra: str
    #: the top-level modules the extra installs: `run` names those missing
    packages: tuple[str, ...]


class RendererType(enum.Enum):
    """A renderer backend, identified by its modules."""

    QT = Backend(
        "composeui.qtcore.renderers",
        "composeui.qtcore.qtapplication",
        "pyside6",
        ("PySide6", "pyqtgraph", "qtpy"),
    )
    TEXTUAL = Backend(
        "composeui.textualcore.renderers",
        "composeui.textualcore.textualapplication",
        "tui",
        ("textual", "textual_fspicker", "textual_plotext"),
    )
    WEB = Backend(
        "composeui.webcore.renderers",
        "composeui.webcore.webapplication",
        "web",
        ("itsdangerous", "markdown_it", "markupsafe", "python_multipart", "starlette", "uvicorn"),
    )


_Factory = Callable[[Any], "Renderer[Any, Any]"]
_logger = logging.getLogger("COMPOSEUI")
_warned_missing_renderers: set[tuple[RendererType, str]] = set()
_warning_lock = Lock()


#: the scripts that draw views on the web, each with the view class that gave it, by key
_web_widgets: dict[str, tuple[str, WebWidget]] = {}
#: the key of the view that shows on a backend without a renderer for a key, with the view class
#: that said so, by key
_replaced_keys: dict[str, tuple[str, str]] = {}


def add_web_widget(key: str, widget: WebWidget, owner: str) -> None:
    """Show on the web the views of the renderer key `key` with the script of `widget`.

    `owner` names the view class that gives it. The class defined again, as a reload does,
    replaces its widget. Raise `ValueError` for a key without a dot, which only ComposeUI's
    views have, and for another widget of another class.
    """
    if _WEB_WIDGET_KEY_PATTERN.fullmatch(key) is None:
        msg = f"the renderer key {key!r} of a web widget needs a dot, as 'acme_knob.knob'"
        raise ValueError(msg)
    known = _web_widgets.get(key)
    if known is None or known[0] == owner:
        _web_widgets[key] = (owner, widget)
    elif known[1] != widget:
        msg = f"{known[0]} and {owner} both give a web widget for the renderer key {key!r}"
        raise ValueError(msg)


def add_replaced_key(key: str, replaced_key: str, owner: str) -> None:
    """Show the views of `key` as those of `replaced_key` on a backend without a renderer for it.

    `owner` names the view class that says so. The first one keeps its say when a subclass
    takes the key back; defined again, as a reload does, it changes it.
    """
    if replaced_key != key and _replaced_keys.get(key, (owner,))[0] == owner:
        _replaced_keys[key] = (owner, replaced_key)


def web_widget(key: str) -> WebWidget | None:
    """Get the script that draws the views of `key` on the web; None if no view gave one.

    A key without one shows as the key that it replaces (`_factory`), with the script of that one.
    """
    tried: set[str] = set()  # two views can replace each other
    while key not in tried:
        known = _web_widgets.get(key)
        if known is not None:
            return known[1]
        tried.add(key)
        key = _replaced_keys.get(key, ("", key))[1]
    return None


def _built_in(renderer_type: RendererType) -> Mapping[str, _Factory]:
    return importlib.import_module(renderer_type.value.renderers).RENDERERS  # type: ignore[no-any-return]


def _own_factory(renderer_type: RendererType, key: str) -> _Factory | None:
    """Get the renderer class of `key`: the backend's own, else the one its package adds.

    On the web, a view's own script comes before its package's renderers.
    """
    built_in = _built_in(renderer_type)
    factory = built_in.get(key)
    if factory is None and renderer_type is RendererType.WEB and key in _web_widgets:
        factory = built_in.get(WEB_WIDGET_KEY)
    if factory is None:
        factory = _package_renderers(renderer_type, key.partition(".")[0]).get(key)
    return factory


def _factory(renderer_type: RendererType, key: str) -> _Factory | None:
    """Get the renderer class of `key`, else the one of the view that it replaces."""
    tried: set[str] = set()  # two views can replace each other
    while key not in tried:
        factory = _own_factory(renderer_type, key)
        replaced = _replaced_keys.get(key)
        if factory is not None or replaced is None:
            return factory
        tried.add(key)
        key = replaced[1]
    return None


@functools.cache
def _entry_points(renderer_type: RendererType) -> dict[str, list[tuple[str, EntryPoint]]]:
    """Find, once, the entry points that add renderers to `renderer_type`'s backend.

    Each comes with its distribution's name, under the top-level module it names. None is
    loaded. A distribution also further on the path is hidden by the first, as on import.
    """
    backend = renderer_type.name.lower()
    found: dict[str, list[tuple[str, EntryPoint]]] = {}
    seen: set[str] = set()
    for distribution in importlib.metadata.distributions():
        entry_points = [
            entry_point
            for entry_point in distribution.entry_points
            if entry_point.group == RENDERERS_GROUP and entry_point.name == backend
        ]
        if not entry_points:
            continue
        metadata = distribution.metadata  # read only here: it opens a file
        if "Name" not in metadata:  # an install cut short, which pip doesn't list
            continue
        name = metadata["Name"]
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        for entry_point in entry_points:
            found.setdefault(entry_point.module.partition(".")[0], []).append((name, entry_point))
    return found


def _package_renderers(renderer_type: RendererType, package: str) -> dict[str, _Factory]:
    """Get the renderers that `package` adds to `renderer_type`'s backend.

    Not kept: each call takes the package's modules as they are, imported again by a reload
    too. Raise `ValueError` for a key the backend has, a key outside the package's name, and
    a key two distributions add.
    """
    built_in = _built_in(renderer_type)
    added: dict[str, _Factory] = {}
    owners: dict[str, str] = {}
    prefix = f"{package}."
    for name, entry_point in _entry_points(renderer_type).get(package, []):
        renderers: Mapping[str, _Factory] = entry_point.load()
        for key, factory in renderers.items():
            if key in built_in:
                msg = f"{name} adds the renderer key {key!r}, which ComposeUI has"
                raise ValueError(msg)
            if not key.startswith(prefix):
                msg = f"{name} adds the renderer key {key!r}, which doesn't start with {prefix!r}"
                raise ValueError(msg)
            if key in owners:
                msg = f"{owners[key]} and {name} both add the renderer key {key!r}"
                raise ValueError(msg)
            owners[key] = name
            added[key] = factory
    return added


def has_renderer(renderer_type: RendererType, key: str) -> bool:
    """Tell whether `renderer_type`'s backend registers `key`, so it shows such views."""
    return _factory(renderer_type, key) is not None


def renders_on_demand(renderer_type: RendererType, key: str) -> bool:
    """Whether `renderer_type`'s renderer of `key` builds the pages or tabs not shown once shown."""
    return bool(getattr(_factory(renderer_type, key), "renders_on_demand", False))


def needs_opengl(renderer_type: RendererType, key: str) -> bool:
    """Whether `renderer_type`'s renderer of `key` draws in an OpenGL widget of the toolkit."""
    return bool(getattr(_factory(renderer_type, key), "needs_opengl", False))


def _warn_missing_renderer(renderer_type: RendererType, key: str, view: Any) -> None:
    missing = (renderer_type, key)
    with _warning_lock:
        if missing in _warned_missing_renderers:
            return
        _warned_missing_renderers.add(missing)
    _logger.warning(
        "The %s backend has no renderer for %s (%s).",
        renderer_type.name.lower(),
        type(view).__name__,
        key,
    )


def create_renderer(renderer_type: RendererType, key: str, view: Any) -> Renderer[Any, Any] | None:
    """Create the renderer registered under `key` by `renderer_type`'s backend.

    Without one for `key`, use the one of the view that it replaces. If there is none either,
    return ``None``. A missing renderer logs a warning once per backend and key, but for a view
    with a script, whose replacement is meant.
    """
    factory = _factory(renderer_type, key)
    if factory is None or (
        key in _replaced_keys
        and key not in _web_widgets
        and _own_factory(renderer_type, key) is None
    ):
        _warn_missing_renderer(renderer_type, key, view)
    return None if factory is None else factory(view)
