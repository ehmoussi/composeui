"""Map abstract renderer keys to each backend's concrete renderer classes.

Adding a backend to ComposeUI means adding one `RendererType` here, with its extra, one
``RENDERERS`` mapping in the backend's renderers module, and
``APPLICATION``/``MODEL_APPLICATION`` in its application module.

A package outside ComposeUI adds a backend of its own with an entry point of the
``composeui.backends`` group: its name is the one that ``--backend`` takes, and its object a
`RendererType` of that name. Any release of ComposeUI can break such a backend.

A package outside ComposeUI adds renderers with an entry point of the ``composeui.renderers``
group per backend: its name is the backend (``qt``, ``textual``, ``web`` or a package's) and its
object a mapping like ``RENDERERS``. Each key starts with the package's name, such as
``composeui_cad.geometry``: a backend loads a package's renderers only to look for a key of
that package that it doesn't have itself.

A view of an app names its own renderer classes in `define_view`, such as
``qt="my_app.qt_widgets:QtAngle"``, without a package; ``others`` names those of the backends that
packages add. A view that a script draws on the web (`composeui.core.webwidget`) needs no web
renderer: the backend shows it with its own renderer of such views, `WEB_WIDGET_KEY`.
"""

from __future__ import annotations

import functools
import importlib
import importlib.metadata
import logging
import re
from threading import Lock
from typing import TYPE_CHECKING, Any, Callable, ClassVar, NamedTuple

import attrs
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping
    from importlib.metadata import EntryPoint

    from composeui.core.renderer import Renderer
    from composeui.core.webwidget import WebWidget

__all__ = ["Backend", "RendererType", "create_renderer"]

#: the group of the entry points by which a package adds renderers to a backend
RENDERERS_GROUP = "composeui.renderers"
#: the group of the entry points by which a package adds a backend
BACKENDS_GROUP = "composeui.backends"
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
    #: ComposeUI's extra that installs what the backend imports, e.g. ``"web"``; empty for the
    #: backend of a package
    extra: str = ""
    #: the top-level modules that the backend needs: `run` names those missing
    packages: tuple[str, ...] = ()


class _OwnBackends(type):
    """Lists ComposeUI's own backends: a loop over `RendererType` gives them."""

    def __iter__(cls) -> Iterator[RendererType]:
        return iter((RendererType.QT, RendererType.TEXTUAL, RendererType.WEB))


@attrs.frozen(eq=False, repr=False)
class RendererType(metaclass=_OwnBackends):
    """A renderer backend, identified by its modules.

    ComposeUI has three, `QT`, `TEXTUAL` and `WEB`, which a loop over the class gives. A package
    makes one more for its own backend, which it keeps in a module: each is compared with ``is``.
    """

    QT: ClassVar[RendererType]
    TEXTUAL: ClassVar[RendererType]
    WEB: ClassVar[RendererType]

    #: in capitals, e.g. ``"QT"``; ``--backend`` takes it in lower case
    name: str
    value: Backend

    @override
    def __repr__(self) -> str:
        return f"RendererType.{self.name}"

    def __copy__(self) -> RendererType:
        return self

    def __deepcopy__(self, _memo: object) -> RendererType:
        return self

    @override
    def __reduce__(self) -> tuple[Callable[[str, Backend], RendererType], tuple[str, Backend]]:
        # e.g. an argument of a job that runs in a process, which compares it with `is`
        return _unpickled, (self.name, self.value)


def _unpickled(name: str, value: Backend) -> RendererType:
    """Get this process's backend of `name`, else, for one that no package declares, a new one."""
    return find_backend(name.lower()) or RendererType(name, value)


RendererType.QT = RendererType(
    "QT",
    Backend(
        "composeui.qtcore.renderers",
        "composeui.qtcore.qtapplication",
        "pyside6",
        ("PySide6", "pyqtgraph", "qtpy"),
    ),
)
RendererType.TEXTUAL = RendererType(
    "TEXTUAL",
    Backend(
        "composeui.textualcore.renderers",
        "composeui.textualcore.textualapplication",
        "tui",
        ("textual", "textual_fspicker", "textual_plotext"),
    ),
)
RendererType.WEB = RendererType(
    "WEB",
    Backend(
        "composeui.webcore.renderers",
        "composeui.webcore.webapplication",
        "web",
        ("itsdangerous", "markdown_it", "markupsafe", "python_multipart", "starlette", "uvicorn"),
    ),
)


def _name(renderer_type: RendererType) -> str:
    """Get the name that ``--backend``, an entry point and `define_view` give a backend."""
    return renderer_type.name.lower()


_Factory = Callable[[Any], "Renderer[Any, Any]"]
_logger = logging.getLogger("COMPOSEUI")
_warned_missing_renderers: set[tuple[RendererType, str]] = set()
_warning_lock = Lock()


#: what each view class gives to show its views, by backend's name (`_name`) and key, with the
#: class: a script of the web, or the path of a renderer class. By name: no package is searched for
#: the backend that a view names. A loop over it takes a copy: another thread can import a view that
#: names a new backend
_given: dict[str, dict[str, tuple[str, WebWidget | str]]] = {"web": {}}
#: the key of the view that shows on a backend without a renderer for a key, with the view class
#: that said so, by key
_replaced_keys: dict[str, tuple[str, str]] = {}


def add_web_widget(key: str, widget: WebWidget, owner: str) -> None:
    """Show on the web the views of the renderer key `key` with the script of `widget`.

    `owner` names the view class that gives it (see `_give`).
    """
    _give("web", key, widget, owner)


def add_renderer_path(backend: str, key: str, path: str, owner: str) -> None:
    """Show the views of the renderer key `key` with the renderer class that `path` names.

    `path` is a module and a class, such as ``"my_app.qt_widgets:QtAngle"``: the module is
    imported when the backend named `backend` looks for the renderer of such a view. Raise
    `ValueError` for another text. `owner` names the view class that gives it (see `_give`).
    """
    module, _, name = path.partition(":")
    if not all(part.isidentifier() for part in (*module.split("."), name)):
        msg = (
            f"{owner}: {backend}={path!r} isn't a module and a renderer class,"
            " such as 'my_app.qt_widgets:QtAngle'"
        )
        raise ValueError(msg)
    _give(backend, key, path, owner)


def _give(backend: str, key: str, shown: WebWidget | str, owner: str) -> None:
    """Keep what shows the views of `key`, which the view class `owner` gives.

    The class defined again, as a reload does, replaces it. Raise `ValueError` for a key without
    a dot, which only ComposeUI's views have, and for something else than another class gave.
    """
    if _GIVEN_KEY_PATTERN.fullmatch(key) is None:
        msg = f"the renderer key {key!r} of a widget needs a dot, as 'acme_knob.knob'"
        raise ValueError(msg)
    given = _given.setdefault(backend, {})
    known = given.get(key)
    if known is None or known[0] == owner:
        given[key] = (owner, shown)
    elif known[1] != shown:
        msg = f"{known[0]} and {owner} both give a {backend} widget for the renderer key {key!r}"
        raise ValueError(msg)


def forget_given(key: str, owner: str, kept: Collection[str]) -> None:
    """Forget what `owner`, defined again, gave for `key` on the backends that aren't in `kept`."""
    for backend, given in list(_given.items()):
        if backend not in kept and given.get(key, ("",))[0] == owner:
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
    given = {backend: dict(shown) for backend, shown in list(_given.items())}
    replaced_keys = dict(_replaced_keys)
    prefixes = tuple(f"{module}." for module in modules)
    for key in [key for key, (owner, _) in _replaced_keys.items() if owner.startswith(prefixes)]:
        del _replaced_keys[key]
    for shown in list(_given.values()):
        for key in [key for key, (owner, _) in shown.items() if owner.startswith(prefixes)]:
            del shown[key]
    with _warning_lock:
        _warned_missing_renderers.clear()  # the new code can name other classes

    def take_back() -> None:
        for backend, shown in list(_given.items()):  # also a backend that the new code named first
            shown.clear()
            shown.update(given.get(backend, {}))
        _replaced_keys.clear()
        _replaced_keys.update(replaced_keys)

    return take_back


def web_widget(key: str) -> WebWidget | None:
    """Get the script that draws the views of `key` on the web; None if no view gave one."""
    script_key = web_widget_key(key)
    shown = None if script_key is None else _given["web"][script_key][1]
    return None if isinstance(shown, str) else shown


def web_widget_key(key: str) -> str | None:
    """Get the key whose class shows the views of `key` on the web; None if no view gave one.

    It is `key`, else the one that it replaces (`_factory`).
    """
    tried: set[str] = set()  # two views can replace each other
    while key not in tried:
        if key in _given["web"]:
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
    given = _given.get(_name(renderer_type), {}).get(key)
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
        msg = f"{owner}: {_name(renderer_type)}={path!r} can't be imported: {error}"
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


def _declared(group: str, name: str | None = None) -> Iterator[tuple[str, EntryPoint]]:
    """Find the entry points of `group`, named `name` if given, with their distribution's name.

    None is loaded. A distribution also further on the path is hidden by the first, as on import.
    """
    seen: set[str] = set()
    for distribution in importlib.metadata.distributions():
        entry_points = [
            entry_point
            for entry_point in distribution.entry_points
            if entry_point.group == group and name in {None, entry_point.name}
        ]
        if not entry_points:
            continue
        metadata = distribution.metadata  # read only here: it opens a file
        if "Name" not in metadata:  # an install cut short, which pip doesn't list
            continue
        distribution_name = metadata["Name"]
        normalized = re.sub(r"[-_.]+", "-", distribution_name).lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        for entry_point in entry_points:
            yield distribution_name, entry_point


def backend_names(default: RendererType) -> list[str]:
    """Get the names that ``--backend`` takes, each once.

    ComposeUI's backends, the packages', then `default`, the app's own, which none may declare.
    """
    own = [_name(backend) for backend in RendererType]
    added = sorted(entry_point.name for _, entry_point in _declared(BACKENDS_GROUP))
    return list(dict.fromkeys([*own, *added, _name(default)]))


def find_backend(name: str) -> RendererType | None:
    """Get the backend that ``--backend`` names: ComposeUI's, else a package's; None without one.

    The installed packages are searched only for a name that ComposeUI's backends don't have.
    Raise `ValueError` when two distributions add it, and for an entry point that gives something
    else than a `RendererType` of its name.
    """
    for backend in RendererType:
        if _name(backend) == name:
            return backend
    declared = list(_declared(BACKENDS_GROUP, name))
    if not declared:
        return None
    if len(declared) > 1:
        msg = f"{' and '.join(owner for owner, _ in declared)} both add the backend {name!r}"
        raise ValueError(msg)
    ((owner, entry_point),) = declared
    found = entry_point.load()
    if not isinstance(found, RendererType) or _name(found) != name:
        msg = (
            f"{owner} adds the backend {name!r} with {found!r}, not with a RendererType named"
            f" {name.upper()!r}: an entry point's name is in lower case"
        )
        raise ValueError(msg)
    return found


@functools.cache
def _entry_points(renderer_type: RendererType) -> dict[str, list[tuple[str, EntryPoint]]]:
    """Find, once, the entry points that add renderers to `renderer_type`'s backend.

    Each comes with its distribution's name, under the top-level module it names.
    """
    found: dict[str, list[tuple[str, EntryPoint]]] = {}
    for name, entry_point in _declared(RENDERERS_GROUP, _name(renderer_type)):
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


def _unknown_backends(renderer_type: RendererType, key: str) -> list[str]:
    """Get the names that the view class of `key` gives a class for, and that no backend has.

    One can be misspelled, such as "tkk", or a backend that isn't installed here. Empty on a
    backend of ComposeUI, which `define_view` names itself: no package is then searched.
    """
    own = {_name(backend) for backend in RendererType}
    if _name(renderer_type) in own:
        return []
    names = {name for name, given in list(_given.items()) if key in given} - own
    return sorted(names.difference(entry.name for _, entry in _declared(BACKENDS_GROUP)))


def _warn_missing_renderer(
    renderer_type: RendererType, key: str, view: Any, *, is_meant: bool
) -> None:
    """Log once that the backend has no renderer for `key`; if `is_meant`, for a wrong name only."""
    missing = (renderer_type, key)
    with _warning_lock:
        if missing in _warned_missing_renderers:
            return
        _warned_missing_renderers.add(missing)
    unknown = _unknown_backends(renderer_type, key)
    if is_meant and not unknown:
        return
    _logger.warning(
        "The %s backend has no renderer for %s (%s).%s",
        _name(renderer_type),
        type(view).__name__,
        key,
        f" It names one for {', '.join(unknown)}: no installed package adds it." if unknown else "",
    )


def create_renderer(renderer_type: RendererType, key: str, view: Any) -> Renderer[Any, Any] | None:
    """Create the renderer registered under `key` by `renderer_type`'s backend.

    Without one for `key`, use the one of the view that it replaces. If there is none either,
    return ``None``. A missing renderer logs a warning once per backend and key, but for a view
    that gives a script or a renderer of another backend, whose replacement is meant, unless the
    view names a backend that no package adds.
    """
    factory = _factory(renderer_type, key)
    if factory is None or (
        key in _replaced_keys
        and (renderer_type, key) not in _warned_missing_renderers  # looked for once, not per view
        and _own_factory(renderer_type, key) is None
    ):
        is_given = any(key in given for given in list(_given.values()))
        is_meant = factory is not None and is_given
        _warn_missing_renderer(renderer_type, key, view, is_meant=is_meant)
    return None if factory is None else factory(view)
