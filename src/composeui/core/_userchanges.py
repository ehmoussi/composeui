"""What a renderer does with the user's changes, whatever its toolkit.

Each function or class gives the view a change that its widget reports, then tells the app. A
backend keeps what its toolkit asks for: its widgets, and how it shows a value. Its renderers take
from `core/backend.py` the names that the three backends use, and from here those that Qt and
Textual alone share, such as `TableChanges`.
"""

from __future__ import annotations

from abc import abstractmethod
from typing import TYPE_CHECKING, Any, TypeVar, cast

from typing_extensions import Protocol

from composeui.core._views.base import take_typed
from composeui.core._views.inputs import DateRangeInputMixin
from composeui.core.renderer import Renderer, ViewLike

if TYPE_CHECKING:
    import datetime
    from collections.abc import Callable, Mapping

    from composeui.core._views.choices import ChoicesShown
    from composeui.core.signal import Signal

TObject = TypeVar("TObject")


class _ValueLike(Protocol):
    value: Any
    value_changed: Signal[Any]


class _CheckedLike(Protocol):
    is_checked: bool
    toggled: Signal[bool]


class _RangeLike(_ValueLike, Protocol):
    minimum: float
    maximum: float
    step: float


def take_value(
    renderer: Renderer[Any, Any], view: _ValueLike, value: object, *, is_typed: bool = False
) -> None:
    """Give `view` the user's `value`, and report it unless the field's converter took it back.

    With `is_typed`, the value is that of a text being typed, which stays if it's refused.
    """
    before = view.value
    with renderer.taking_text() if is_typed else renderer.stop_refresh():
        view.value = value
    if view.value != before:
        view.value_changed.emit(view.value)


def take_checked(renderer: Renderer[Any, Any], view: _CheckedLike, *, is_checked: bool) -> None:
    """Check `view` or not as the user did, and report it unless its converter took it back."""
    with renderer.stop_refresh():
        view.is_checked = is_checked
    if view.is_checked == is_checked:
        view.toggled.emit(is_checked)


def take_handles(
    renderer: Renderer[Any, Any], view: _RangeLike, positions: tuple[int, int], rules: Any
) -> None:
    """Give `view` the range at the `positions` of its two handles, by the `rules` of its mixin."""
    value = rules.moved(view.value, positions, view.minimum, view.maximum, view.step)
    # the web posts both positions for each handle: one post can hold the other's
    if value != view.value:
        take_value(renderer, view, value)


def take_number(
    renderer: Renderer[Any, Any], view: object, text: str, parse: Callable[[str], float]
) -> None:
    """Give `view` the number typed: none for an empty text, or one that `parse` can't read."""
    value: float | None = None
    is_number = True
    if text != "":
        try:
            value = parse(text)
        except ValueError:  # such as "-", maybe on the way to "-5"
            is_number = False
    with renderer.taking_text():
        take_typed(view, value, is_unread=not is_number)


def take_end(
    renderer: Renderer[Any, Any],
    view: _ValueLike,
    index: int,
    date: datetime.date | None,
    show_end: Callable[[int, datetime.date | None], None],
) -> None:
    """Give `view` the user's date for the end `index` of its range (0 the start, 1 the end).

    `show_end` shows the other end when it followed this one; not the one typed in, whose text the
    user writes.
    """
    before = view.value
    value = DateRangeInputMixin.with_end(before, index, date)
    other = 1 - index
    has_followed = value[other] != before[other]
    with renderer.taking_text():
        if has_followed:
            take_typed(view, value, part=other)  # it shows a date, whatever was typed there
        else:
            view.value = value
    if has_followed:
        show_end(other, value[other])
    if view.value != before:  # else the field's converter took it back
        view.value_changed.emit(view.value)


class ChoicesViewLike(ViewLike, Protocol):
    """What a renderer needs of a choice of several values."""

    selected: list[Any]
    has_search: bool
    search: str
    has_check_all: bool
    check_all_text: str
    search_text: str
    selected_changed: Signal[list[Any]]

    @property
    def shown(self) -> ChoicesShown: ...

    def shown_once(self, name: str, value: Any) -> ChoicesShown: ...

    def select_keys(self, keys: Mapping[str, bool]) -> bool: ...

    def check_all(self, *, is_checked: bool) -> bool: ...


class ChoicesChanges(Renderer[ChoicesViewLike, TObject]):
    """The user's changes of a choice of several values, whose widget Qt or Textual draws."""

    @abstractmethod
    def _show(self, widget: TObject, shown: ChoicesShown) -> None:
        """Show the choices that the search leaves, and which are checked."""

    def _after_user_change(self, *, is_changed: bool) -> None:
        """Show the view as the user left it, and tell if the choice changed."""
        # only the widget's own signals call it
        self._show(cast("TObject", self._rendered_object), self._view.shown)
        if is_changed:
            self._view.selected_changed.emit(self._view.selected)

    def _toggle(self, key: str, is_checked: bool) -> None:
        with self.stop_refresh():
            is_changed = self._view.select_keys({key: is_checked})
        self._after_user_change(is_changed=is_changed)

    def _check_all(self, is_checked: bool) -> None:
        # the box's state as the user saw it change, partly checked to checked
        with self.stop_refresh():
            is_changed = self._view.check_all(is_checked=is_checked)
        self._after_user_change(is_changed=is_changed)

    def _search(self, text: str) -> None:
        with self.stop_refresh():
            self._view.search = text
        self._after_user_change(is_changed=False)
