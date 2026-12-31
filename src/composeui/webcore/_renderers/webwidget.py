"""The web renderer of a view that a script of the app or of a package draws (`WebWidget`).

The page's `widgets.js` calls the script. The script draws in an element that no answer swaps, so
it keeps what the user did there, such as a zoom. Beside it, each field of the view has a hidden
element of its own that holds its value as JSON: an answer swaps those of the fields that changed.

The element of a field that the script changes (`JS_TWO_WAY`) is a text field that the user never
sees: `page.js` posts its value as it does a typed text, one post at a time, before any other post,
and again when an answer is lost.

A signal that the script emits (`JS_EVENT`) has no element: each `view.emit` is a post of its own.

The views that it holds are drawn as in a layout, each in a place of its own (`data-cui-view`) that
the script puts where it wants. An answer swaps them by their ids, wherever they are.
"""

from __future__ import annotations

import json
import logging
import math
import types
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Final,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
)
from urllib.parse import quote

import attrs
from markupsafe import Markup
from typing_extensions import override

from composeui.core._json import plain_number, read_json
from composeui.core._views.base import OMIT, view_fields
from composeui.core.registry import web_widget, web_widget_key
from composeui.core.view import CONVERTER, FormRowView, View
from composeui.core.webwidget import JS_EVENT, JS_TWO_WAY
from composeui.webcore._renderers.containers import WebTabPageRenderer
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import failed_text, is_agreed, log_refused, refused_text
from composeui.webcore.webrenderer import (
    _WHOLE,
    UnsupportedEventError,
    WebRenderer,
    _is_shown,
    _view_html,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from attrs import AttrsInstance

    from composeui.core.webwidget import WebWidget

_LOGGER = logging.getLogger("COMPOSEUI")
#: what the page knows of the view beside its own fields: shown, enabled, its tooltip
_STATE: Final = ""
#: the fields of a form row that its script's element follows: its label, and its error
_ROW_FIELDS: Final = ("label", "log_message", "log_type", "has_form_error")
#: the fields that the views in the widget follow
_PASSED_ON: Final = ("is_enabled", "is_visible")


class RefusedValueError(UnsupportedEventError):
    """A value that the view's field or signal can't take, or for one that isn't the page's."""

    def __init__(self, renderer: WebRenderer[Any], reason: str) -> None:
        super().__init__(renderer, "input")
        self.args = (reason,)


@attrs.frozen
class _Fields:
    """The fields of a view class that its script gets."""

    #: whether the script changes each, by name
    shown: dict[str, bool]
    #: the type of each, its annotation resolved
    types: dict[str, Any]
    #: those that stay on the server: a change of one shows nothing
    kept: frozenset[str]
    #: the signals that the script emits, by name: the type of the value of each, or None
    events: dict[str, Any]
    #: those typed with a view, also an optional one that holds none yet
    views: frozenset[str]


#: what `widgets.js` adds to the `view` of a script: a field of the same name would hide it
_GIVEN_BY_PAGE: Final = ("emit", "is_dark", "set", "views")

#: read once per class: a session has a renderer for each view
_FIELDS: dict[type[View], _Fields] = {}


def _kept_fields(keyed: type[View]) -> set[str]:
    """Get the settings of the view that a script replaces, which stay on the server.

    They are its fields that a study leaves out. Some name folders of the server, such as
    `server_roots`. One that a class with a script declares again goes to the page.
    """
    settings: set[str] = set()
    declared: set[str] = set()
    for base in keyed.__mro__:
        if not attrs.has(base):
            continue
        fields = attrs.fields(base)
        if vars(base).get("_gives_script", False):
            declared.update(field.name for field in fields if not field.inherited)
        else:
            settings.update(field.name for field in fields if field.metadata.get(OMIT))
    return settings - declared


def _fields_between(keyed: type[View], key: str | None) -> set[str]:
    """Get the fields that `keyed` inherits from the classes between it and another of its `key`.

    Those classes have another key, for their own renderer on Qt or Textual: the script never got
    what they add, such as a folder of the server.
    """
    between: set[str] = set()
    declared: set[str] = set()
    for base in keyed.__mro__:
        if not attrs.has(base):
            continue
        names = {field.name for field in attrs.fields(base) if not field.inherited}
        above = (vars(other).get("_renderer_key") for other in base.__mro__)
        if getattr(base, "_renderer_key", None) != key and key in above:
            between |= names
        else:
            declared |= names
    return between - declared


def _is_view_type(field_type: Any) -> bool:
    """Tell whether a field of `field_type` holds a view, or can hold one.

    Unlike the function of this name that the study uses, also for a type variable: a generic view
    can hold a view of any class.
    """
    if isinstance(field_type, TypeVar):
        return any(map(_is_view_type, field_type.__constraints__ or (field_type.__bound__,)))
    origin, args = get_origin(field_type), get_args(field_type)
    if origin is Annotated:
        return _is_view_type(args[0])
    if origin in {Union, getattr(types, "UnionType", Union)}:  # from Python 3.10
        return any(map(_is_view_type, args))
    cls = field_type if origin is None else origin
    return isinstance(cls, type) and issubclass(cls, View)


def _event_type(cls: type[View], signal: attrs.Attribute[Any]) -> Any:
    """Get the type of the value that `signal` emits, or None for a signal without arguments."""
    # a bare `Signal` has none either, as `SignalNoArgs` is before Python 3.11
    types: tuple[Any, ...] = getattr(signal.type, "__args__", ())
    if len(types) > 1:
        msg = f"{cls.__name__}.{signal.name} is JS_EVENT: its signal can have one argument at most"
        raise TypeError(msg)
    return types[0] if len(types) == 1 else None


def _fields_of(cls: type[View]) -> _Fields:
    fields = _FIELDS.get(cls)
    if fields is None:
        attrs.resolve_types(cast("type[AttrsInstance]", cls))
        # the nearest class with the script's key: a subclass without a key, or with another one
        # for its own renderer on Qt or Textual, adds data that the page must not get
        key = web_widget_key(cast("str", cls._renderer_key))
        nearest = next(base for base in cls.__mro__ if "_renderer_key" in vars(base))
        with_key = (base for base in cls.__mro__ if vars(base).get("_renderer_key") == key)
        keyed = next(with_key, nearest)  # an unrelated view can share the key of a subclass
        given = {field.name for field in view_fields(keyed)}
        base = FormRowView if issubclass(cls, FormRowView) else View
        between = _fields_between(keyed, key)
        views = frozenset(field.name for field in view_fields(cls) if _is_view_type(field.type))
        kept = frozenset(
            _kept_fields(keyed)
            | between
            | {field.name for field in view_fields(cls) if field.name not in given}
        ).difference(views)
        left_out = kept.union(field.name for field in view_fields(base))
        shown = [
            field
            for field in view_fields(cls)
            if field.name in given - left_out - views and not field.name.startswith("_")
        ]
        for field in shown:
            if field.name in _GIVEN_BY_PAGE:
                msg = (
                    f"{cls.__name__}.{field.name}: the page gives the script its own"
                    f" view.{field.name}. Give the field another name"
                )
                raise TypeError(msg)
        known = {field.name for field in attrs.fields(cast("type[AttrsInstance]", keyed))} - between
        fields = _Fields(
            {field.name: bool(field.metadata.get(JS_TWO_WAY)) for field in shown},
            {field.name: field.type for field in shown},
            kept,
            {
                field.name: _event_type(cls, field)
                for field in attrs.fields(cast("type[AttrsInstance]", cls))
                if field.metadata.get(JS_EVENT) and field.name in known
            },
            views,
        )
        _FIELDS[cls] = fields
    return fields


def _is_same(value: Any, posted: Any) -> bool:
    """Tell whether two JSON values are equal: 5 and 5.0 are, 1 and True aren't."""
    if isinstance(value, dict) and isinstance(posted, dict):
        return value.keys() == posted.keys() and all(
            _is_same(value[key], posted[key]) for key in value
        )
    if isinstance(value, list) and isinstance(posted, list):
        return len(value) == len(posted) and all(map(_is_same, value, posted))
    return isinstance(value, bool) == isinstance(posted, bool) and bool(value == posted)


def posted_value(text: str, value_type: Any) -> tuple[Any, str] | None:
    """Read the JSON `text` that a script set as a `value_type`; None unless it is one.

    Give the value, and its JSON as the page gets it. A conversion alone would take 5.7 as the
    int 5, or any text as a true bool: the value must give the same JSON again.
    """
    try:
        posted = read_json(text)
        value = CONVERTER.structure(posted, value_type)
        shown = value_json(value)
        return (value, shown) if _is_same(read_json(shown), posted) else None
    except Exception:  # noqa: BLE001 (cattrs raises a bare one for a value out of a `Literal`)
        return None


def files_html(key: str, widget: WebWidget) -> Markup:
    """Render the attributes that name the files of a script, which `widgets.js` loads."""
    folder = f"/_composeui/widget-files/{key}/"
    return Html(' data-script="{}" data-stylesheets="{}"').format(
        folder + quote(widget.script),
        json.dumps([folder + quote(name) for name in widget.stylesheets]),
    )


def _plain_key(key: Any) -> Any:
    number = plain_number(key)
    return key if number is None else number


def set_field_html(
    field_id: str,
    attributes: Markup,
    value: str,
    widget_id: str,
    names: Mapping[str, str | int],
) -> Markup:
    """Render the hidden field that holds a value that a script sets, and posts it with `names`.

    `attributes` are its others, such as ` disabled`.
    """
    return Html(
        '<input id="{field_id}"{attributes} type="text"'
        ' name="value" value="{value}" hx-post="/_composeui/widget/{widget_id}"'
        ' hx-vals="{vals}" data-typed-text data-moved-pause="0" hx-trigger="typed"'
        ' data-post-event hx-swap="none" autocomplete="off" hidden>'
    ).format(
        field_id=field_id,
        attributes=attributes,
        value=value,
        widget_id=widget_id,
        vals=json.dumps(names),
    )


def value_json(value: Any) -> str:
    """Write a value for a script: a field of its view, or the cell that it draws.

    A number that JSON can't hold, such as a NaN for a missing measure, is null. A NumPy array or a
    column of a dataframe is a list.
    """
    data = CONVERTER.unstructure(value)
    try:
        return json.dumps(data, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError):
        return json.dumps(_plain(data), allow_nan=False, separators=(",", ":"))


def _plain(data: Any) -> Any:
    """Get `data` as JSON can hold it, with None for each number that isn't finite."""
    if data is None or isinstance(data, (str, int)):
        return data
    if hasattr(data, "tolist"):  # an array or a number of NumPy, or a column of a dataframe
        data = data.tolist()
    if isinstance(data, dict):
        return {_plain_key(key): _plain(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [_plain(value) for value in data]
    return None if isinstance(data, float) and not math.isfinite(data) else data


def _views_of(view: View, names: frozenset[str]) -> dict[str, View]:
    """Get the views in the fields `names` of `view`, which its script puts in its widget.

    Also those that a subclass adds, unlike its data (`_Fields.kept`): they are there to be shown.
    """
    views = {
        field.name: held
        for field in view_fields(type(view))
        if field.name in names and isinstance(held := getattr(view, field.name), View)
    }
    if len(views) > 0 and isinstance(view, FormRowView):
        msg = f"{type(view).__name__} holds views: the script of a form row can't show them"
        raise TypeError(msg)
    if any(all(held is not found for found in views.values()) for held in view.children_views):
        msg = (
            f"{type(view).__name__} holds views in a list, or in a field that isn't typed with a"
            " view: its script shows only those in fields of their own"
        )
        raise TypeError(msg)
    # one with a renderer of its own, such as a script's, needs no tabs around it
    if any(isinstance(held.renderer, WebTabPageRenderer) for held in views.values()):
        msg = f"{type(view).__name__} holds a TabPage, which only the tabs of a TabView can show"
        raise TypeError(msg)
    return {name: held for name, held in views.items() if not name.startswith("_")}


class WebWidgetRenderer(WebRenderer[View]):
    _role = "web_widget"
    is_labelable = False
    _part_marks = ("_changed",)

    def __init__(self, view: View) -> None:
        super().__init__(view)
        fields = _fields_of(type(view))
        self._views = _views_of(view, fields.views)
        self._fields = fields.shown
        self._kept = fields.kept
        self._events = fields.events
        #: the fields whose elements the next answer swaps, `_STATE` for the view's own state
        self._changed: set[str] = set()
        self._refresh_dispatcher.update(dict.fromkeys(self._fields, self._mark_dirty))
        self._is_row = isinstance(view, FormRowView)
        key = type(view)._renderer_key  # noqa: SLF001 (the views' own rule)
        assert key is not None  # `define_view` asks for one with a script
        widget = web_widget(key)
        assert widget is not None  # the registry gives this renderer to such views only
        self._key = key
        self._widget = widget
        if self._is_row:
            self._refresh_dispatcher.update(dict.fromkeys(_ROW_FIELDS, self._mark_dirty))

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    @override
    def shows(self, child: WebRenderer[Any]) -> bool:
        return self._is_agreed and any(
            child._view is view  # noqa: SLF001 (a renderer of this backend)
            for view in self._views.values()
        )

    @override
    def passes_events(self, child: WebRenderer[Any]) -> bool:
        # the page never shows a view of a private field, but a crafted post can name it
        return child.is_drawn_apart or self.shows(child)

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        if attr_name in self._kept:  # the script draws nothing of it
            return
        if attr_name in self._fields:
            self._changed.add(attr_name)
        elif attr_name in _ROW_FIELDS:
            self._changed.add(_STATE)
        else:
            self._mark_state()
        super().refresh_attribute(attr_name, value)
        if attr_name in _PASSED_ON:
            # the views in it are disabled or hidden too. No answer swaps the widget with them, as
            # it does a layout: what the script drew around them would go
            for child in self.children:
                child.refresh_attribute(attr_name, getattr(child._view, attr_name))  # noqa: SLF001 (a renderer of this backend)

    @override
    def show_again(self, parts: Mapping[str, Any] = _WHOLE) -> None:
        if len(parts) == 0:
            self._mark_state()
            self._changed.update(self._fields)
        super().show_again(parts)

    def _mark_state(self) -> None:
        """Swap the view's state, and the fields that the page posts, disabled with it."""
        self._changed.add(_STATE)
        self._changed.update(name for name, is_two_way in self._fields.items() if is_two_way)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        changed, self._changed = self._changed, set()
        if oob:
            # in the order of the fields, the state first
            names = [name for name in (_STATE, *self._fields) if name in changed]
            return Markup("").join(self._part_html(name, oob=True) for name in names)
        key, widget = self._key, self._widget
        has_agreement = self._is_agreed
        if not has_agreement:
            log_refused(
                f"{type(self._view).__name__} doesn't show", key, widget.needs, self._agreed_needs
            )
        # without its files, the page's script leaves the message in the widget's place
        files = files_html(key, widget) + Markup(' aria-busy="true"')
        if len(self._events) > 0:
            files += Html(' data-events="{}"').format(json.dumps(list(self._events)))
        tr = self._view.tr
        return Html(
            '<div {root}{row}><div data-web-widget="{widget_id}"{files}></div>'
            '<div role="alert" class="alert alert-error alert-soft"{hidden}>{failed}</div>'
            "{parts}{views}</div>"
        ).format(
            root=self._root_attributes(oob=False),
            # a group, as a script can draw several controls: the row's label names it
            row=self._row_attributes() + Markup(' role="group"') if self._is_row else "",
            widget_id=self.widget_id,
            files=files if has_agreement else "",
            hidden=Markup(" hidden") if has_agreement else "",
            failed=failed_text(tr) if has_agreement else refused_text(tr),
            parts=Markup("").join(
                self._part_html(name, oob=False) for name in (_STATE, *self._fields)
            ),
            views=self._views_html() if has_agreement else "",
        )

    def _views_html(self) -> Markup:
        """Get the views that it holds, hidden until the script puts each in its widget."""
        places = [
            Html('<div data-cui-view="{}">{}</div>').format(name, _view_html(view))
            for name, view in self._views.items()
            # the page draws a dialog at its end, whatever holds it
            if _is_shown(view) and not getattr(view.renderer, "is_drawn_apart", False)
        ]
        if len(places) == 0:
            return Markup()
        return Html('<div data-cui-views class="mt-6 flex flex-col gap-6" hidden>{}</div>').format(
            Markup("").join(places)
        )

    @property
    def _is_agreed(self) -> bool:
        """Whether the app agreed to all that the script needs: else the page draws nothing."""
        return is_agreed(self._widget.needs, self._agreed_needs)

    @property
    @override
    def has_agreement(self) -> bool:
        return self._is_agreed and super().has_agreement

    def _part_html(self, name: str, *, oob: bool) -> Markup:
        """Get the element that holds the value of the field `name`, or the view's state."""
        swap = Markup(' hx-swap-oob="true"') if oob else Markup()
        if name == _STATE:
            label_id, descriptions = self._row_ids()
            row = Html(' data-invalid="{}" data-label="{}" data-descriptions="{}"').format(
                json.dumps(self._is_row_invalid), label_id or "", " ".join(descriptions)
            )
            return Html(
                '<div id="{}-state"{} data-hidden="{}" data-title="{}" data-enabled="{}"'
                ' data-takes-events="{}"{} hidden></div>'
            ).format(
                self.widget_id,
                swap,
                json.dumps(not self._view.is_visible),
                self._title(),
                json.dumps(self.is_enabled),
                json.dumps(self._takes_values),
                row if self._is_row else "",
            )
        value = self._field_json(name)
        if not self._fields[name]:
            return Html(
                '<div id="{}-field-{}"{} data-field="{}" data-value="{}" hidden></div>'
            ).format(self.widget_id, name, swap, name, value)
        disabled = Markup() if self._takes_values else Markup(" disabled")
        return set_field_html(
            f"{self.widget_id}-field-{name}",
            Html('{} data-field="{}"{}').format(swap, name, disabled),
            value,
            self.widget_id,
            {"field": name},
        )

    @property
    def _takes_values(self) -> bool:
        """Whether the script can set a value or emit a signal: the server refuses it otherwise."""
        return self.is_enabled and self._is_view_shown

    def _field_json(self, name: str) -> str:
        value = getattr(self._view, name)
        try:
            return value_json(value)
        except (TypeError, ValueError) as error:
            msg = (
                f"{type(self._view).__name__}.{name} can't go to the page as JSON: {error}. Give"
                " the field numbers, texts, lists or dicts, or start its name with _ to keep it"
                " on the server"
            )
            raise TypeError(msg) from error

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "emit":
            self._emit(form.get("signal", ""), form.get("value"))
            return
        if event != "input":
            super().dispatch(event, form)
        name = form.get("field", "")
        if not self._fields.get(name, False):
            msg = f"{type(self._view).__name__} has no JS_TWO_WAY field {name!r}"
            raise RefusedValueError(self, msg)
        value, shown = self._posted_value(name, form.get("value", ""))
        before = self._field_json(name)
        # the page can post a value again, e.g. after a post that failed: emitted once
        if shown == before:
            return
        field = attrs.fields_dict(cast("type[AttrsInstance]", type(self._view)))[name]
        try:
            if field.validator is not None:
                field.validator(self._view, field, value)
        except (ValueError, TypeError, ArithmeticError) as error:
            # the user's value, out of the field's limits: the page goes back to the view's
            _LOGGER.debug("%s.%s refused: %s", type(self._view).__name__, name, error)
            self._send(name)
            return
        with self.stop_refresh():
            setattr(self._view, name, value)
        after = self._field_json(name)
        if after != shown:  # changed by a hook of the field
            self._send(name)
        if after == before:  # e.g. a value cut at the limit where it was
            return
        getattr(self._view, f"{name}_changed").emit(getattr(self._view, name))

    def _emit(self, name: str, text: str | None) -> None:
        """Emit the signal `name` with the value whose JSON is `text`, None for no value."""
        view_name = type(self._view).__name__
        if name not in self._events:
            msg = f"{view_name} has no JS_EVENT signal {name!r}"
            raise RefusedValueError(self, msg)
        value_type = self._events[name]
        signal = getattr(self._view, name)
        if text is None and value_type is None:
            signal.emit()
            return
        found = None if text is None or value_type is None else posted_value(text, value_type)
        if found is None:
            shown = "no value" if text is None else f"the value {text[:100]}"
            msg = f"{view_name}.{name} can't emit {shown}"
            raise RefusedValueError(self, msg)
        signal.emit(found[0])

    def _posted_value(self, name: str, text: str) -> tuple[Any, str]:
        """Read the JSON `text` as the type of the field `name`; raise unless it is that type's.

        Give the value, and its JSON as the page gets it.
        """
        found = posted_value(text, _fields_of(type(self._view)).types[name])
        if found is None:
            msg = f"{type(self._view).__name__}.{name} can't hold the value {text[:100]}"
            raise RefusedValueError(self, msg)
        return found

    def _send(self, name: str) -> None:
        """Have the next answer bring the field `name`, whose value the page doesn't show."""
        self._changed.add(name)
        self._mark_dirty(self._view, self.widget_id, None)
