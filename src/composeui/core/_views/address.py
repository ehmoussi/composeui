"""What a page's address holds of its views (`address_views`), so that a link opens them again."""

from __future__ import annotations

import datetime
import enum
import functools
import math
import numbers
import weakref
from collections import deque
from typing import TYPE_CHECKING, Any, Callable, Optional, Union, cast
from urllib.parse import urlencode

import attrs

from composeui.core._views.base import View, _left_out
from composeui.core._views.choices import ChoicesMixin, MultiValuesMixin
from composeui.core._views.containers import _ROUTE_PATTERN, TabView
from composeui.core._views.controls import (
    CheckBoxMixin,
    LimitedSlider,
    RangeSliderMixin,
    SliderMixin,
    _RangeSliderBase,
    within_limits,
)
from composeui.core._views.files import PathInputMixin
from composeui.core._views.inputs import (
    DateInputMixin,
    DateRangeInputMixin,
    FloatInputMixin,
    InputMixin,
    IntInputMixin,
    PasswordInputMixin,
    parse_decimal,
)
from composeui.core._views.navigation import TAB_QUERY, Router, shown_routers
from composeui.core._views.tables import RecordTableView, SourceTableView, TableMixin, split_pattern
from composeui.core.reactivity import Source, batch, follow, is_enabled, outside_reaction, untracked

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence

    from composeui.core._views.containers import PageView
    from composeui.core._views.main import MainView

#: the longest query that the views take in an address: a proxy refuses a longer header, and a
#: chat cuts a longer link. Past it, the address holds none of them, rather than a part, which
#: would open other views than the ones shown
MAX_ADDRESS_QUERY = 2000

#: every choice of a list, whatever they are: a list filled later with others keeps them all
_ALL = "*"
#: between a range's two ends; an end at its limit is empty, whatever the limit is
_RANGE = ".."

_NONE_LEFT = object()

#: a view's state in an address, by what follows its key: "" for its only text, and for a
#: table, ``.sort``, ``.search`` and a name per filter
_Texts = dict[str, str]

_AnyTable = Union[TableMixin, SourceTableView]


def _joined(keys: Iterable[str]) -> str:
    """Write several choices as one text: a comma between two, escaped in a choice."""
    return ",".join(
        key.replace("\\", "\\\\").replace(",", "\\,").replace(_ALL, "\\*") or "\\e" for key in keys
    )


def _split(text: str) -> list[str]:
    """Read the choices that `_joined` wrote."""
    if text == "":
        return []
    keys = [""]
    letters = iter(text)
    for letter in letters:
        if letter == ",":
            keys.append("")
        elif letter == "\\":
            escaped = next(letters, "")
            keys[-1] += "" if escaped == "e" else escaped
        else:
            keys[-1] += letter
    return keys


def _choice_key(position: int, value: object) -> str:
    """Get what names a choice in an address, which outlives the list of today's choices.

    So a number or a date is its text, where a study saves its position (`_value_key`).
    """
    if value is None:
        return ""
    if isinstance(value, enum.Enum):
        return value.name
    if isinstance(value, (str, numbers.Number, datetime.date)):
        return str(value)
    return str(position)


def _keyed(view: ChoicesMixin[Any]) -> Iterator[tuple[str, Any]]:
    for position, value in enumerate(view.values.values()):
        yield _choice_key(position, value), value


def _selected_keys(view: MultiValuesMixin[Any]) -> Iterator[str]:
    """Get the keys of `selected`, in one pass: it is in the order of `values`."""
    selected = iter(view.selected)
    wanted = next(selected, _NONE_LEFT)
    for key, value in _keyed(view):
        if wanted is value or wanted == value:
            yield key
            wanted = next(selected, _NONE_LEFT)


def _date(text: str) -> Optional[datetime.date]:
    return None if text == "" else datetime.date.fromisoformat(text)


def _date_text(date: Optional[datetime.date]) -> str:
    return "" if date is None else date.isoformat()


def _column_names(table: _AnyTable) -> list[str]:
    """Get the name of each column: a record's field, a source's column, else its position."""
    if isinstance(table, SourceTableView):
        return table.column_names
    if isinstance(table, RecordTableView):
        return [column.field for column in table.columns]
    return [str(index) for index in range(len(table.headers))]


def _filter_suffix(name: str) -> str:
    """Get what a filter's key adds to its table's: another dot for a name that a setting has."""
    return f"..{name}" if name in ("sort", "search") or name.startswith(".") else f".{name}"


def _table_texts(table: _AnyTable) -> _Texts:
    names = _column_names(table)

    def name_of(column: Any) -> str:
        return column if isinstance(column, str) else names[column]

    texts = {_filter_suffix(name_of(column)): text for column, text in table.filters.items()}
    if table.search != "":
        texts[".search"] = table.search
    if table.sort_column is not None:
        name = name_of(table.sort_column)
        if table.sort_descending:
            name = f"-{name}"
        elif name.startswith(("-", "+")):
            name = f"+{name}"
        texts[".sort"] = name
    return texts


def _is_range(slider: object) -> bool:
    return isinstance(slider, _RangeSliderBase)


def _slider_text(slider: Any) -> str:
    if not _is_range(slider):
        return str(slider.value)
    limits = (slider.minimum, slider.maximum, slider.step)
    low, high = slider.positions(slider.value, *limits)
    last = slider.step_rules.last_position(*limits)
    ends = ("" if low == 0 else slider.value[0], "" if high == last else slider.value[1])
    return f"{ends[0]}{_RANGE}{ends[1]}"


def _texts(view: View) -> _Texts:
    """Get what an address holds of `view`, one of those that `_check_view` takes."""
    # an `object`: mypy finds some of the mixins incompatible with `View`
    shown: object = view
    if isinstance(shown, (TableMixin, SourceTableView)):
        return _table_texts(shown)
    if isinstance(shown, MultiValuesMixin):
        is_all = len(shown.selected) == len(shown.values)
        text = _ALL if is_all else _joined(_selected_keys(shown))
    elif isinstance(shown, ChoicesMixin):
        chosen = cast("Any", shown).value
        text = next((key for key, value in _keyed(shown) if value == chosen), "")
    elif isinstance(shown, LimitedSlider):
        text = _slider_text(shown)
    elif isinstance(shown, CheckBoxMixin):
        text = str(int(shown.is_checked))
    elif isinstance(shown, TabView):
        text = str(shown.current_index)
    elif isinstance(shown, DateInputMixin):
        text = _date_text(shown.value)
    elif isinstance(shown, DateRangeInputMixin):
        text = _RANGE.join(map(_date_text, shown.value))
    elif isinstance(shown, (FloatInputMixin, IntInputMixin)):
        text = "" if shown.value is None else str(shown.value)
    else:
        assert isinstance(shown, InputMixin)  # `_check_view`
        text = shown.text
    return {"": text}


def _set_table(table: Any, texts: _Texts) -> bool:
    names = _column_names(table)
    if len(names) == 0:
        return False
    # a table of text or records takes its columns by position, a large one by name
    is_large = isinstance(table, SourceTableView)
    columns: dict[str, Any] = {
        name: name if is_large else index for index, name in enumerate(names)
    }
    sort = texts.get(".sort", "")
    is_descending = sort.startswith("-")
    column = columns.get(sort[1:] if sort.startswith(("-", "+")) else sort)
    if not is_large:
        column = table.loadable("sort_column", column)
    filters = {
        columns[name]: texts[_filter_suffix(name)]
        for name in names
        if texts.get(_filter_suffix(name), "") != ""
    }
    settings = {
        "search": texts.get(".search", ""),
        "filters": table.loadable("filters", filters),
        "sort_descending": is_descending and column is not None,
        "sort_column": column,
    }
    for name, value in settings.items():
        if getattr(table, name) != value:
            setattr(table, name, value)
    return True


def _set_choice(view: Any, text: str) -> bool:
    if len(view.values) == 0:
        return False
    values: dict[str, Any] = {}
    for key, value in _keyed(view):
        values.setdefault(key, value)
    if not isinstance(view, MultiValuesMixin):
        if text in values or text == "":
            view.value = values.get(text)
            return True
        return False
    if text == _ALL:
        view.selected = list(view.values.values())
        return True
    asked = dict.fromkeys(_split(text))
    known = [values[key] for key in asked if key in values]
    if len(known) > 0 or len(asked) == 0:
        view.selected = known
    # every choice there is, but not all that will be: a filter filled again would take all
    return len(asked) == len(known) < len(view.values)


def _set_slider(slider: Any, text: str) -> bool:
    """Move the handles as near as the limits let; False if they may still change for it."""
    number: Callable[[str], Any] = (
        int if isinstance(slider, (SliderMixin, RangeSliderMixin)) else float
    )

    def read(end: str) -> Any:
        value = number(end)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(end)
        return value

    value: Any
    # an end that a link asks at a limit would move with it: an address leaves this one out
    is_at_limit = False
    if _is_range(slider):
        low, high = text.split(_RANGE)
        value = (
            slider.minimum if low == "" else read(low),
            slider.maximum if high == "" else read(high),
        )
        if "" not in (low, high) and value[0] > value[1]:
            raise ValueError(text)
        is_at_limit = (low != "" and value[0] <= slider.minimum) or (
            high != "" and value[1] >= slider.maximum
        )
    else:
        value = read(text)
    kept = within_limits(slider, value)
    slider.value = kept
    return bool(kept == value) and not is_at_limit


def _set_tab(tabs: TabView, text: str) -> None:
    index = int(text)
    if index in range(len(tabs.tabs)):
        tab = tabs.tabs[index]
        if tab.is_visible and tab.is_enabled:
            tabs.current_index = index


def _set_texts(view: View, texts: _Texts) -> bool:
    """Have `view` show `texts`, as `_texts` gets them; False if it can't yet, or not all.

    Raise `ValueError` for a text that it never takes.
    """
    shown: object = view
    if isinstance(shown, (TableMixin, SourceTableView)):
        return _set_table(shown, texts)
    text = texts[""]
    if isinstance(shown, ChoicesMixin):
        return _set_choice(shown, text)
    if isinstance(shown, LimitedSlider):
        return _set_slider(shown, text)
    if isinstance(shown, CheckBoxMixin):
        shown.is_checked = {"0": False, "1": True}.get(text, shown.is_checked)
    elif isinstance(shown, TabView):
        _set_tab(shown, text)
    else:
        _set_field(shown, text)
    return True


def _set_field(shown: object, text: str) -> None:
    if isinstance(shown, DateInputMixin):
        shown.value = _date(text)
    elif isinstance(shown, DateRangeInputMixin):
        start, end = text.split(_RANGE)
        shown.value = (_date(start), _date(end))
    elif isinstance(shown, FloatInputMixin):
        shown.value = None if text == "" else parse_decimal(text)
    elif isinstance(shown, IntInputMixin):
        shown.value = None if text == "" else int(text)
    else:
        assert isinstance(shown, InputMixin)  # `_check_view`
        if text.isprintable():  # one line, as a field takes it
            shown.text = text


def _limits(view: View) -> tuple[object, ...]:
    """Get what decides whether `view` can show a text: its choices, limits or columns."""
    shown: Any = view
    if isinstance(shown, ChoicesMixin):
        return (shown.values,)
    if isinstance(shown, LimitedSlider):
        slider: Any = shown
        return (slider.minimum, slider.maximum, slider.step)
    if isinstance(shown, SourceTableView):
        return (shown.source,)
    return tuple(_column_names(shown)) if isinstance(shown, TableMixin) else ()


def _without_patterns(texts: _Texts, *known: _Texts) -> _Texts:
    """Leave out of a table's `texts` the ``/regex/`` filters that none of `known` has.

    `known` is what the table shows, and what the app started it with. Any site can link
    to an address, and a costly regular expression stops the whole server.
    """
    return {
        suffix: text
        for suffix, text in texts.items()
        if suffix in (".sort", ".search")
        or any(each.get(suffix) == text for each in known)
        or not split_pattern(text.strip())[1]
    }


#: the views that an address takes: those with a state that a short text holds
_ADDRESSED = (
    TableMixin,
    SourceTableView,
    ChoicesMixin,
    LimitedSlider,
    CheckBoxMixin,
    TabView,
    DateInputMixin,
    DateRangeInputMixin,
    FloatInputMixin,
    IntInputMixin,
    InputMixin,
)


def _is_empty_choice(view: View) -> bool:
    return isinstance(view, ChoicesMixin) and len(view.values) == 0


def _check_view(owner: View, key: str, view: object) -> None:
    where = f"{type(owner).__name__}.address_views"
    if _ROUTE_PATTERN.fullmatch(key) is None or key == TAB_QUERY:
        msg = (
            f"{where} has the key {key!r}: a key is made of letters, digits, '_' and '-' only,"
            f" and isn't {TAB_QUERY!r}, which the web's addresses take."
        )
        raise ValueError(msg)
    # a path names a file of the user's computer or of the server. The browser's history, a copied
    # link and a proxy's log hold an address, so no password
    if not isinstance(view, _ADDRESSED) or isinstance(view, (PathInputMixin, PasswordInputMixin)):
        msg = (
            f"{where} gives {type(view).__name__} for {key!r}: an address holds only fields of"
            " one line (but no password), dates, choices, check boxes, sliders, tabs and tables."
        )
        raise TypeError(msg)


@attrs.define(eq=False)
class _Addressed:
    """A view of `address_views`, and what an address asked of it."""

    key: str
    view: View
    #: what it shows as the app starts, which an address leaves out
    start: _Texts
    #: what an address asked, until all that it asked shows
    asked: Optional[_Texts] = None
    #: whether it can't show `asked` yet, such as a choice that a job loads. The page's address
    #: keeps it meanwhile
    waits: bool = False
    #: its limits as it last tried to show `asked`, and what it showed then: once it shows
    #: something else within the same limits, the user or the app chose otherwise
    tried: tuple[tuple[object, ...], _Texts] = ((), {})
    #: whether a choice of the user in it is known (`ViewsAddress._watch`)
    is_watched: bool = False
    #: a choice without any to choose from as the app started: it starts on what the app
    #: chooses with the first ones
    starts_later: bool = False

    def shown(self) -> _Texts:
        """Get what it shows, or is about to."""
        if self.waits and self.asked is not None:
            return self.asked
        self.start_late()
        return _texts(self.view)

    def ask(self, asked: _Texts) -> None:
        """Show `asked` now, or once it can."""
        if isinstance(self.view, ChoicesMixin) and _texts(self.view) != asked:
            self.show(self.start)  # shown if `asked` has to wait, rather than the last choice
        self.asked = asked
        self.try_asked()

    def try_asked(self) -> None:
        assert self.asked is not None
        self.waits = not self.show(self.asked)
        self.tried = (_limits(self.view), _texts(self.view))

    def try_again(self) -> bool:
        """Show `asked` if something changed since it last tried; tell whether that shows."""
        before = _texts(self.view)
        if self.tried == (_limits(self.view), before):
            return False
        self.try_asked()
        return _texts(self.view) != before

    def drop_replaced(self) -> bool:
        is_replaced = self.is_replaced()
        if is_replaced:
            self.drop()
        return is_replaced

    def drop(self) -> None:
        self.asked = None
        self.waits = False

    def is_replaced(self) -> bool:
        """Tell whether it shows something else than it did, within the same limits."""
        limits, shown = self.tried
        return _limits(self.view) == limits and _texts(self.view) != shown

    def start_late(self) -> None:
        """Take what a choice now shows as its start, once it has some to choose from."""
        view: Any = self.view
        if self.starts_later and len(view.values) > 0:
            self.starts_later = False
            self.start = _texts(self.view)

    def query(self) -> dict[str, str]:
        """Get its part of the address: what differs from its start, "" for a setting removed."""
        shown = self.shown()
        return {
            f"{self.key}{suffix}": shown.get(suffix, "")
            for suffix in {**self.start, **shown}
            if shown.get(suffix, "") != self.start.get(suffix, "")
        }

    def part(self, query: Mapping[str, str]) -> _Texts:
        """Get what `query` asks of it, by what follows its key."""
        if not isinstance(self.view, (TableMixin, SourceTableView)):
            return {"": query[self.key]} if self.key in query else {}
        size = len(self.key)
        return {key[size:]: text for key, text in query.items() if key.startswith(f"{self.key}.")}

    def show(self, texts: _Texts) -> bool:
        """Show `texts` if it can; tell whether nothing is left to wait for."""
        self.start_late()
        if _texts(self.view) == texts:
            return True
        token = _left_out.set([])  # a link's old value is no news for the log
        try:
            return _set_texts(self.view, texts)
        except ValueError:  # a text that the view never takes: it stays as it is
            return True
        finally:
            _left_out.reset(token)


class ViewsAddress:
    """The views of a main view and of its pages that the address holds (`address_views`).

    The web writes them in the address (`query`), and gives them back from it (`open`). On every
    backend, a link of the app sets them too (`split`, then `show`).
    """

    def __init__(self, main_view: MainView) -> None:
        self._main_view = weakref.ref(main_view)
        #: the main view's first router, whose pages have addresses
        self._router = next(
            (view for view in main_view.children_views if isinstance(view, Router)), None
        )
        own = self._views_of(main_view, set())
        #: the views of the main view, then of each page, by its id; none for a page without any
        self._own = own
        self._pages: dict[int, list[_Addressed]] = {}
        if self._router is not None:
            self._add_pages(self._router, {view.key for view in own})
        #: read by `_show_asked`, which runs again as an address asks
        self._asked = Source(lambda _paths: "address")
        self._follows = False
        #: how many times `_show_asked` may still show again what a reactive method replaced as
        #: it ran for an address; 0 once they all ran: a change is then the user's or the app's
        self._passes = 0

    def _views_of(self, owner: Union[MainView, PageView], taken: set[str]) -> list[_Addressed]:
        found = []
        for key, view in owner.address_views().items():
            _check_view(owner, key, view)
            if key in taken:
                msg = (
                    f"{type(owner).__name__}.address_views has the key {key!r}, which the main"
                    " view or a page around this one has too: an address holds both."
                )
                raise ValueError(msg)
            found.append(_Addressed(key, view, _texts(view), starts_later=_is_empty_choice(view)))
        return found

    def _add_pages(self, router: Router, taken: set[str]) -> None:
        routers = deque([(router, taken)])
        while len(routers) > 0:
            current, keys = routers.popleft()
            for page in current.pages:
                views = self._views_of(page, keys)
                if len(views) > 0:
                    self._pages[id(page)] = views
                inner = current._inner.get(page.route)  # noqa: SLF001 (the router's own pages)
                if inner is not None:
                    routers.append((inner, keys | {view.key for view in views}))

    def _shown(self, pages: Iterable[Optional[PageView]]) -> list[list[_Addressed]]:
        """Get the views that the address of `pages` holds: the main view's, then each page's."""
        return [self._own, *(self._pages.get(id(page), []) for page in pages)]

    def _shown_now(self) -> list[list[_Addressed]]:
        routers = [] if self._router is None else shown_routers(self._router)
        return self._shown(router.current_page for router in routers)

    def query(self) -> dict[str, str]:
        """Get what the address holds of the views shown; nothing past `MAX_ADDRESS_QUERY`."""
        with untracked():
            query = {
                key: text
                for views in self._shown_now()
                for view in views
                for key, text in view.query().items()
            }
        # first the texts' length: a long one isn't written to be measured
        size = sum(len(text) for text in query.values())
        if size > MAX_ADDRESS_QUERY or len(urlencode(query)) > MAX_ADDRESS_QUERY:
            return {}
        return query

    def takes(self, router: Router) -> bool:
        """Tell whether the pages of `router` are those of the addresses."""
        return router is self._router

    def split(
        self, pages: Sequence[Optional[PageView]], query: Mapping[str, str]
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Get what `query` asks of the views of `pages`, and the rest, which is the app's."""
        taken = {
            f"{view.key}{suffix}"
            for views in self._shown(pages)
            for view in views
            for suffix in view.part(query)
        }
        return (
            {key: text for key, text in query.items() if key in taken},
            {key: text for key, text in query.items() if key not in taken},
        )

    def show(
        self, pages: Sequence[Optional[PageView]], query: Mapping[str, str], *, is_whole: bool
    ) -> bool:
        """Have the views of `pages` show what `query` asks; tell whether one changed.

        What `query` leaves out goes back to its start: an address holds only what differs from
        it. In the main view or the page of the views asked, or in all with `is_whole`, for an
        address opened; none for a query that asks nothing.
        """
        groups = self._shown(pages)
        if is_whole:
            groups = [[view for views in groups for view in views]]
        is_changed = False
        if self._passes == 0:  # else asked in this event too, by a navigation before this one
            self._drop_shown()
        with batch(), untracked():
            for views in groups:
                parts = [view.part(query) for view in views]
                if not any(parts):
                    continue
                for view, part in zip(views, parts):
                    before = view.shown()
                    # no address that the app writes has a longer text
                    asked = {
                        **view.start,
                        **{
                            key: text
                            for key, text in part.items()
                            if len(text) <= MAX_ADDRESS_QUERY
                        },
                    }
                    if is_whole and isinstance(view.view, (TableMixin, SourceTableView)):
                        asked = _without_patterns(asked, before, view.start)
                    view.ask(asked)
                    if len(part) == 0:
                        view.drop()
                    is_changed |= view.shown() != before
            self._follow_asked()
        return is_changed

    def open(self, query: Mapping[str, str]) -> None:
        """Show what the address of an app without pages asks."""
        self.show([], self.split([], query)[0], is_whole=True)

    def names(self, query: Mapping[str, str]) -> bool:
        """Tell whether `query` asks something of the views shown."""
        return any(view.part(query) for views in self._shown_now() for view in views)

    def take_start(self) -> None:
        """Take what the views show as their start: the app's own code has just set them."""
        for views in [self._own, *self._pages.values()]:
            for view in views:
                if not view.waits:
                    view.start = _texts(view.view)
                    view.starts_later = _is_empty_choice(view.view)

    def forget(self) -> None:
        """Drop what waits: another study took the place of the one that the address opened."""
        self._passes = 0
        for view in self._held():
            view.drop()

    def _held(self) -> list[_Addressed]:
        """Get the views that the last address asked, until all that it asked shows."""
        return [
            view
            for views in [self._own, *self._pages.values()]
            for view in views
            if view.asked is not None
        ]

    def _watch(self, view: _Addressed) -> None:
        """Drop what an address asked of `view` once the user chooses in it.

        Known by its signal: the app can change the choices for it, in the same event.
        """
        shown: Any = view.view
        if view.is_watched or not isinstance(shown, (ChoicesMixin, LimitedSlider)):
            return
        view.is_watched = True
        name = shown.choice_field if isinstance(shown, ChoicesMixin) else "value"
        getattr(shown, f"{name}_changed").connect(functools.partial(self._drop_chosen, view))

    def _drop_chosen(self, view: _Addressed, *_chosen: object) -> None:
        if self._passes > 0:
            return  # asked since the user chose, by the app's own callback of the choice
        view.drop()
        self._drop_shown()

    def _drop_shown(self) -> None:
        """Leave the views that show what an address asked to the app: only the others wait."""
        for view in self._held():
            if not view.waits:
                view.drop()

    def _follow_asked(self) -> None:
        """Show what waits once it can, and again what a reactive method replaces now.

        Such as the city of an address: its country fills the cities, and chooses the first.
        """
        held = self._held()
        if not (is_enabled() or any(view.waits for view in held)):
            self.forget()  # no reactive method: nothing replaces them
            return
        if len(held) == 0:
            return
        for view in held:
            self._watch(view)
        self._passes = len(held)
        if not self._follows:
            self._follows = True
            main_view = self._main_view()
            assert main_view is not None  # it holds this object
            follow(main_view, "address_views", self._show_asked, is_last=True)
        self._asked.changed()

    def _show_asked(self) -> None:
        """Have the views asked show what they can, once the reactive methods ran.

        Each change that it makes runs these methods, then it, again.
        """
        self._asked.read()
        held = self._held()
        for view in held:
            _limits(view.view)
            _texts(view.view)
        main_view = self._main_view()
        if len(held) == 0 or main_view is None:
            return
        # an event of its own, not the user's: its callbacks may fill the choices read above
        with outside_reaction(), main_view._keeping_saved():  # noqa: SLF001 (the main view's study)
            if self._passes == 0 and len([view for view in held if view.drop_replaced()]) > 0:
                self._drop_shown()
            shown = {id(view) for views in self._shown_now() for view in views}
            is_changed = False
            is_new = False
            is_over = False
            for view in self._held():
                waited = view.waits
                if view.try_again():
                    is_changed = True
                    is_new |= waited and id(view) in shown
                    is_over |= waited and not view.waits
            if is_over:  # what a reactive method now chooses for it is replaced too
                self._passes = len(held)
            else:
                self._passes = max(self._passes - 1, 0) if is_changed else 0
            if self._passes == 0 and not any(view.waits for view in held):
                self.forget()
            if is_new and self._router is not None:
                self._router._tell_views_changed()  # noqa: SLF001 (the router of the addresses)
