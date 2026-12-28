"""Map abstract renderer keys to each backend's concrete renderer classes.

Adding a backend means adding one `RendererType` member here, with its extra, one
``RENDERERS`` mapping in the backend's renderers module, and
``APPLICATION``/``MODEL_APPLICATION`` in its application module.

A package outside ComposeUI adds renderers with an entry point of the ``composeui.renderers``
group per backend: its name is the backend (``qt``, ``textual`` or ``web``) and its object
a mapping like ``RENDERERS``. Each key starts with the package's name, such as
``composeui_cad.geometry``: a backend loads a package's renderers only to look for a key of
that package that it doesn't have itself.

A view of an app names its own renderer classes in `define_view`, such as
``qt="my_app.qt_widgets:QtAngle"``, without a package. A view that a script draws on the web
(`composeui.core.webwidget`) needs no web renderer: the backend shows it with its own renderer of
such views, `WEB_WIDGET_KEY`.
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
    from collections.abc import Collection, Mapping
    from importlib.metadata import EntryPoint

    from composeui.core.renderer import Renderer
    from composeui.core.webwidget import WebWidget

__all__ = ["Backend", "RendererType", "create_renderer"]

#: the group of the entry points by which a package adds renderers to a backend
RENDERERS_GROUP = "composeui.renderers"
#: the web backend's renderer of each view that a script draws (`add_web_widget`)
WEB_WIDGET_KEY = "web_widget"
#: a key of a view that gives what shows it, which is also a part of its script's address
_GIVEN_KEY_PATTERN = re.compile(r"\w[\w-]*(\.\w[\w-]*)+", re.ASCII)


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


#: what each view class gives to show its views, by backend and key, with the class: a script of
#: the web, or the path of a renderer class
_given: dict[RendererType, dict[str, tuple[str, WebWidget | str]]] = {
    renderer_type: {} for renderer_type in RendererType
}
#: the key of the view that shows on a backend without a renderer for a key, with the view class
#: that said so, by key
_replaced_keys: dict[str, tuple[str, str]] = {}


def add_web_widget(key: str, widget: WebWidget, owner: str) -> None:
    """Show on the web the views of the renderer key `key` with the script of `widget`.

    `owner` names the view class that gives it (see `_give`).
    """
    _give(RendererType.WEB, key, widget, owner)


def add_renderer_path(renderer_type: RendererType, key: str, path: str, owner: str) -> None:
    """Show the views of the renderer key `key` with the renderer class that `path` names.

    `path` is a module and a class, such as ``"my_app.qt_widgets:QtAngle"``: the module is
    imported when `renderer_type`'s backend looks for the renderer of such a view. Raise
    `ValueError` for another text. `owner` names the view class that gives it (see `_give`).
    """
    module, _, name = path.partition(":")
    if not all(part.isidentifier() for part in (*module.split("."), name)):
        msg = (
            f"{owner}: {renderer_type.name.lower()}={path!r} isn't a module and a renderer class,"
            " such as 'my_app.qt_widgets:QtAngle'"
        )
        raise ValueError(msg)
    _give(renderer_type, key, path, owner)


def _give(renderer_type: RendererType, key: str, shown: WebWidget | str, owner: str) -> None:
    """Keep what shows the views of `key`, which the view class `owner` gives.

    The class defined again, as a reload does, replaces it. Raise `ValueError` for a key without
    a dot, which only ComposeUI's views have, and for something else than another class gave.
    """
    if _GIVEN_KEY_PATTERN.fullmatch(key) is None:
        msg = f"the renderer key {key!r} of a widget needs a dot, as 'acme_knob.knob'"
        raise ValueError(msg)
    given = _given[renderer_type]
    known = given.get(key)
    if known is None or known[0] == owner:
        given[key] = (owner, shown)
    elif known[1] != shown:
        backend = renderer_type.name.lower()
        msg = f"{known[0]} and {owner} both give a {backend} widget for the renderer key {key!r}"
        raise ValueError(msg)


def forget_given(key: str, owner: str, kept: Collection[RendererType]) -> None:
    """Forget what `owner`, defined again, gave for `key` on the backends that aren't in `kept`."""
    for renderer_type, given in _given.items():
        if renderer_type not in kept and given.get(key, ("",))[0] == owner:
            del given[key]


def set_replaced_key(key: str, replaced_key: str | None, owner: str) -> None:
    """Show the views of `key` as those of `replaced_key` on a backend without a renderer for it.

    `owner` names the view class that says so. The first one keeps its say when a subclass
    takes the key back; defined again, as a reload does, it changes it, or takes it back with
    a `replaced_key` of None.
    """
    if replaced_key == key or _replaced_keys.get(key, (owner,))[0] != owner:
        return
    if replaced_key is None:
        _replaced_keys.pop(key, None)
    else:
        _replaced_keys[key] = (owner, replaced_key)


def forget_views_of(modules: Collection[str]) -> Callable[[], None]:
    """Forget what the view classes of `modules` gave; return a function that takes it back.

    For a reload, which imports `modules` again: a class renamed there would keep its key. When
    the new code fails, the previous classes show again as before.
    """
    given = {renderer_type: dict(shown) for renderer_type, shown in _given.items()}
    replaced_keys = dict(_replaced_keys)
    prefixes = tuple(f"{module}." for module in modules)
    for key in [key for key, (owner, _) in _replaced_keys.items() if owner.startswith(prefixes)]:
        del _replaced_keys[key]
    for shown in _given.values():
        for key in [key for key, (owner, _) in shown.items() if owner.startswith(prefixes)]:
            del shown[key]

    def take_back() -> None:
        for renderer_type, previous in given.items():
            _given[renderer_type].clear()
            _given[renderer_type].update(previous)
        _replaced_keys.clear()
        _replaced_keys.update(replaced_keys)

    return take_back


def web_widget(key: str) -> WebWidget | None:
    """Get the script that draws the views of `key` on the web; None if no view gave one."""
    script_key = web_widget_key(key)
    shown = None if script_key is None else _given[RendererType.WEB][script_key][1]
    return None if isinstance(shown, str) else shown


def web_widget_key(key: str) -> str | None:
    """Get the key whose class shows the views of `key` on the web; None if no view gave one.

    It is `key`, else the one that it replaces (`_factory`).
    """
    tried: set[str] = set()  # two views can replace each other
    while key not in tried:
        if key in _given[RendererType.WEB]:
            return key
        tried.add(key)
        key = _replaced_keys.get(key, ("", key))[1]
    return None


def _built_in(renderer_type: RendererType) -> Mapping[str, _Factory]:
    return importlib.import_module(renderer_type.value.renderers).RENDERERS  # type: ignore[no-any-return]


def _own_factory(renderer_type: RendererType, key: str) -> _Factory | None:
    """Get the renderer class of `key`: the backend's own, else the one its package adds.

    What the view class itself gives comes before its package's renderers.
    """
    built_in = _built_in(renderer_type)
    factory = built_in.get(key)
    given = _given[renderer_type].get(key)
    if factory is None and given is not None:
        owner, shown = given
        if not isinstance(shown, str):
            return built_in[WEB_WIDGET_KEY]
        return _load_factory(renderer_type, shown, owner)
    if factory is None:
        factory = _package_renderers(renderer_type, key.partition(".")[0]).get(key)
    return factory


def _load_factory(renderer_type: RendererType, path: str, owner: str) -> _Factory:
    """Import the renderer class that `path` names, given by the view class `owner`.

    Not kept: each call takes the module as it is, imported again by a reload too.
    """
    module, _, name = path.partition(":")
    try:
        factory: _Factory = getattr(importlib.import_module(module), name)
    except (ImportError, AttributeError) as error:
        msg = f"{owner}: {renderer_type.name.lower()}={path!r} can't be imported: {error}"
        raise ImportError(msg) from error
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
    that gives a script or a renderer of another backend, whose replacement is meant.
    """
    factory = _factory(renderer_type, key)
    if factory is None or (
        key in _replaced_keys
        and not any(key in given for given in _given.values())
        and _own_factory(renderer_type, key) is None
    ):
        _warn_missing_renderer(renderer_type, key, view)
    return None if factory is None else factory(view)
