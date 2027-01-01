"""The web renderers of choices: radio groups, combo boxes and check lists."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Callable, TypeVar, cast

from markupsafe import Markup
from typing_extensions import override

from composeui.core._json import read_json
from composeui.core._views.choices import walk_tree
from composeui.core.backend import (
    emit_if_made,
    is_vertical,
    take_expanded_node,
    take_node,
    take_value,
)
from composeui.core.renderer import ViewLike
from composeui.core.view import TreeView
from composeui.webcore.changes import _DIRTY
from composeui.webcore.markup import Html

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from composeui.core.view import TreeNode, TreePath, View
import hashlib
from typing import TYPE_CHECKING, Generic

from typing_extensions import Protocol

from composeui.core.view import SEARCH_DELAY_MS
from composeui.webcore.webrenderer import (
    _MARK_ICONS,
    WebRenderer,
    _file_icon,
    _icon,
    max_height_style,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core.backend import ChoicesShown, OptionsShown
    from composeui.core.signal import Signal
    from composeui.core.view import Orientation, TreeFound
    from composeui.webcore._renderers.forms import WebFormLabelRenderer


TValue = TypeVar("TValue")


class ValuesViewLike(ViewLike, Protocol, Generic[TValue]):
    value: TValue | None
    values: dict[str, TValue]
    value_changed: Signal[TValue | None]

    @property
    def options(self) -> list[tuple[str, str]]: ...

    def serialize_value(self) -> str | None: ...

    def deserialize_value(self, key: str | None) -> TValue | None: ...


class _WebValuesRenderer(WebRenderer[ValuesViewLike[TValue]], Generic[TValue]):
    """A choice among `values`, identified on the wire by its key (see `options`).

    The same key as `serialize_value`/`deserialize_value`, which also turn a stale or
    bogus key into `None` with a warning instead of the `ValueError` `_check_value`
    would raise.
    """

    def __init__(self, view: ValuesViewLike[TValue]) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "value": self._mark_dirty,
                "values": self._mark_dirty,
            }
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "change":
            super().dispatch(event, form)
        # the field is named after the widget id, so two groups never share a radio set
        key = form.get(self.widget_id, "")
        self._pick(None if key == "" else self._view.deserialize_value(key))

    def _pick(self, value: TValue | None) -> None:
        """Take the user's choice, reported unless it's the current one."""
        if value != self._view.value:
            take_value(self, self._view, value)

    def _htmx_attributes(self) -> Markup:
        return Html(
            ' name="{}" hx-post="/_composeui/widget/{}" hx-trigger="change"'
            ' hx-vals=\'{{"event": "change"}}\' hx-swap="none"'
        ).format(self.widget_id, self.widget_id)


class RadioGroupViewLike(ValuesViewLike[TValue], Protocol):
    orientation: Orientation


class WebRadioGroupRenderer(_WebValuesRenderer[TValue]):
    _role = "radio_group"
    is_labelable = False

    def __init__(self, view: RadioGroupViewLike[TValue]) -> None:
        super().__init__(view)
        self._refresh_dispatcher["orientation"] = self._mark_dirty

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        selected = self._view.serialize_value()
        disabled = "" if self.is_enabled else " disabled"
        options = Markup("").join(
            Html(
                '<label class="label cursor-pointer gap-2 text-base-content">'
                '<input type="radio" class="radio radio-sm radio-primary" value="{key}"'
                "{value}{htmx_attributes}"
                ' autocomplete="off"{disabled}>'
                "{label}</label>"
            ).format(
                key=key,
                value=" checked" if key == selected else "",
                htmx_attributes=self._htmx_attributes(),
                disabled=disabled,
                label=label,
            )
            for key, label in self._view.options
        )
        # a radio group's view: a combo box, the other view of the base, has no orientation
        orientation = cast("RadioGroupViewLike[TValue]", self._view).orientation
        return Html(
            '<div {root_attributes}{row_attributes} role="radiogroup" class="{layout}">'
            "{options}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            row_attributes=self._row_attributes(),
            layout=_VERTICAL_CLASS if is_vertical(orientation) else _HORIZONTAL_CLASS,
            options=options,
        )


class ComboBoxViewLike(ValuesViewLike[TValue], Protocol):
    has_search: bool
    search: str
    search_text: str

    @property
    def shown(self) -> OptionsShown: ...


class WebComboBoxRenderer(_WebValuesRenderer[TValue]):
    """A `<select>`; with a search, daisyUI's dropdown, open while the focus is in it.

    The dropdown holds a search field and a list of buttons, a choice each, which post
    their key as the `<select>` does. What the user's search or pick changes swaps apart
    (`_mark_parts`), never the search field, which keeps the focus and the text being typed.
    """

    _role = "combobox"
    _view: ComboBoxViewLike[TValue]
    _part_marks = ("_dirty_parts", "_is_whole_dirty")

    def __init__(self, view: ComboBoxViewLike[TValue]) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(("has_search", "search", "search_text"), self._mark_dirty)
        )
        self._refresh_dispatcher.update(
            dict.fromkeys(("value", "values", "max_shown", "more_text"), self._mark_shown)
        )
        #: the parts to swap, "summary" or "list", unless the whole is
        self._dirty_parts: set[str] = set()
        self._is_whole_dirty = False

    @override
    def _mark_dirty(self, view: ValuesViewLike[TValue], rendered_object: str, value: Any) -> None:
        self._is_whole_dirty = True
        super()._mark_dirty(view, rendered_object, value)

    def _mark_shown(self, view: ValuesViewLike[TValue], rendered_object: str, value: Any) -> None:
        """Swap the choices and the summary of a list with a search, else the whole.

        Not the search field, which an app's change, such as of the choices as the list opens,
        would swap under the user's typing: the new field would come without the keys typed.
        """
        if self._view.has_search and _DIRTY.get() is not None:
            self._mark_parts("summary", "list")
        else:
            self._mark_dirty(view, rendered_object, value)

    def _mark_parts(self, *parts: str) -> None:
        # only inside a request
        self._dirty_parts.update(parts)
        cast("dict[str, WebRenderer[Any]]", _DIRTY.get())[self.widget_id] = self

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        parts, self._dirty_parts = self._dirty_parts, set()
        is_whole, self._is_whole_dirty = self._is_whole_dirty or not oob or not parts, False
        if not self._view.has_search:
            return self._select_html(oob=oob)
        if is_whole:
            return self._dropdown_html(oob=oob)
        renders = {"summary": self._summary_html, "list": self._list_html}
        return Markup("").join(
            render(oob=True) for part, render in renders.items() if part in parts
        )

    def _select_html(self, *, oob: bool) -> Markup:
        selected = self._view.serialize_value()
        disabled = "" if self.is_enabled else " disabled"
        # an empty choice only while nothing is selected, as Qt's combobox shows nothing
        empty = Markup('<option value="" selected></option>') if selected is None else ""
        options = Markup("").join(
            Html('<option value="{key}"{value}>{label}</option>').format(
                key=key, value=" selected" if key == selected else "", label=label
            )
            for key, label in self._view.options
        )
        return Html(
            '<select {root_attributes}{row_attributes} class="select w-full"{htmx_attributes}'
            ' autocomplete="off"{disabled}>{empty}{options}</select>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            row_attributes=self._row_attributes(),
            htmx_attributes=self._htmx_attributes(),
            disabled=disabled,
            empty=empty,
            options=options,
        )

    def _dropdown_html(self, *, oob: bool) -> Markup:
        return Html(
            # `data-fit-dropdown`: the page's script keeps the list within the window
            '<div {root_attributes} class="dropdown w-full" data-picker data-fit-dropdown'
            ' hx-trigger="list-opened" hx-post="/_composeui/widget/{widget_id}"'
            ' hx-vals=\'{{"event": "opened"}}\' hx-swap="none">{summary}'
            # as wide as its choices, not as the closed list, which a row without shares
            # makes as narrow as the chosen label
            '<div tabindex="-1" class="dropdown-content card z-30 mt-2 w-max min-w-full'
            ' max-w-[calc(100vw-2rem)] bg-base-100 p-2 shadow-lg">'
            '<label class="input input-sm mb-2 w-full">{search_icon}'
            '<input id="{widget_id}-search" type="search" name="search" value="{search}"'
            ' placeholder="{search_text}" aria-label="{search_text}"'
            ' aria-controls="{widget_id}-list" hx-trigger="input changed delay:{delay}ms, search"'
            ' hx-post="/_composeui/widget/{widget_id}" hx-vals=\'{{"event": "search"}}\''
            ' hx-swap="none" hx-sync="this:queue last" autocomplete="off"{disabled}></label>'
            # posts Enter in the search field, with its text (`page.js`)
            '<span hidden data-pick="{widget_id}" hx-trigger="pick"'
            ' hx-post="/_composeui/widget/{widget_id}" hx-include="#{widget_id}-search"'
            ' hx-vals=\'{{"event": "pick"}}\' hx-swap="none"></span>'
            "{list}</div></div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            summary=self._summary_html(oob=False),
            search_icon=_icon("search"),
            widget_id=self.widget_id,
            search=self._view.search,
            search_text=self._view.search_text,
            delay=SEARCH_DELAY_MS,
            disabled=Markup("") if self.is_enabled else Markup(" disabled"),
            list=self._list_html(oob=False),
        )

    def _summary_html(self, *, oob: bool) -> Markup:
        # a div, not a button: daisyUI's dropdown opens as it takes the focus, which a
        # button doesn't take on every browser's click
        selected = self._view.serialize_value()
        label = next((label for key, label in self._view.options if key == selected), "")
        return Html(
            '<div id="{widget_id}-summary" tabindex="{tabindex}" role="button"'
            ' aria-haspopup="listbox"{row_attributes}{labelled_by}'
            ' class="select w-full{disabled_class}"{oob}>{label}</div>'
        ).format(
            widget_id=self.widget_id,
            tabindex=0 if self.is_enabled else -1,
            row_attributes=self._row_attributes(),
            labelled_by=self._labelled_by(),
            disabled_class=Markup("")
            if self.is_enabled
            else Markup(" pointer-events-none opacity-50"),
            oob=Markup(' hx-swap-oob="true"') if oob else Markup(),
            label=label,
        )

    def _labelled_by(self) -> Markup:
        """Name the dropdown by the row's label, which can't name a `<div>` with its `for`."""
        # a row's label is a form label's: a cast, so the base names no renderer at run time
        label = cast("WebFormLabelRenderer | None", self._row_renderer("label"))
        if label is None or not label.has_text():
            return Markup()
        return Html(' aria-labelledby="{}"').format(label.text_id)

    def _option_id(self, key: str) -> str:
        """Get the id of a choice's button: the same as long as its key, for htmx to focus it.

        After a swap, htmx gives the focus to the element with the id of the one that had it,
        which keeps the dropdown open. A digest, as a key is any text, and an id holds no space.
        """
        return f"{self.widget_id}-option-{hashlib.blake2s(key.encode(), digest_size=8).hexdigest()}"

    def _list_html(self, *, oob: bool) -> Markup:
        shown = self._view.shown
        selected = self._view.serialize_value()
        # the choices are out of Tab's order, which leaves the list in one press: the arrow
        # keys move through them (`page.js`)
        options = Markup("").join(
            Html(
                '<li role="presentation"><button id="{option_id}" type="button" role="option"'
                ' tabindex="-1" aria-selected="{is_selected}" class="{active}" name="{widget_id}"'
                ' value="{key}" hx-post="/_composeui/widget/{widget_id}"'
                ' hx-vals=\'{{"event": "change"}}\' hx-swap="none" data-close-dropdown'
                "{disabled}>{label}</button></li>"
            ).format(
                option_id=self._option_id(key),
                is_selected="true" if key == selected else "false",
                active=Markup("menu-active") if key == selected else Markup(""),
                widget_id=self.widget_id,
                key=key,
                disabled=Markup("") if self.is_enabled else Markup(" disabled"),
                label=label,
            )
            for key, label in shown.options
        )
        more = (
            Html(
                '<li role="presentation" class="px-3 py-1 text-sm italic text-base-content/60">'
                "{}</li>"
            ).format(shown.more)
            if shown.more != ""
            else Markup()
        )
        return Html(
            '<ul id="{widget_id}-list" role="listbox" class="menu menu-sm w-full max-h-72'
            ' flex-nowrap overflow-y-auto p-0"{oob}>{options}{more}</ul>'
        ).format(
            widget_id=self.widget_id,
            oob=Markup(' hx-swap-oob="true"') if oob else Markup(),
            options=options,
            more=more,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "opened":
            emit_if_made(cast("View", self._view), "opened")
            return
        if event == "search":
            with self.stop_refresh():
                self._view.search = form.get("search", "")
            self._mark_parts("list")
            return
        if event == "pick" and self._view.has_search:
            self._pick_found(form.get("search", ""))
            return
        super().dispatch(event, form)
        if self._view.has_search:
            # unchanged too: a stale page, shown again as the view is
            self._mark_parts("summary", "list")

    def _pick_found(self, search: str) -> None:
        """Pick as Enter in the search field does: the current choice if found, else the first.

        By the text posted, not the choices that the page shows: those of an older search, when
        the user presses Enter before the answer to their typing.
        """
        with self.stop_refresh():
            self._view.search = search
        keys = [key for key, _label in self._view.shown.options]
        if len(keys) > 0 and self._view.serialize_value() not in keys:
            self._pick(self._view.deserialize_value(keys[0]))
        self._mark_parts("summary", "list")


class MultiValuesViewLike(ViewLike, Protocol):
    selected: list[Any]
    has_search: bool
    search: str
    has_check_all: bool
    check_all_text: str
    search_text: str
    selected_changed: Signal[list[Any]]

    @property
    def shown(self) -> ChoicesShown: ...

    def select_keys(self, keys: Mapping[str, bool]) -> bool: ...

    def check_all(self, *, is_checked: bool) -> bool: ...


#: the layout of the choices of a radio group or a check list, one above the other
_VERTICAL_CLASS = "flex flex-col gap-1"
#: the layout of the choices side by side, wrapping onto the next line when the row is full
_HORIZONTAL_CLASS = "flex flex-wrap gap-x-6 gap-y-2"
#: the class of a tree's lists of nodes: clipped to a pane too narrow for them, the focus
#: rings at their edges left whole
_TREE_CLASS = "flex flex-col gap-0.5 overflow-clip [overflow-clip-margin:4px]"
#: the attributes of a choice of several values that the web shows, each swapping it whole
_CHOICES_ATTRIBUTES = (
    "values",
    "selected",
    "search",
    "has_search",
    "has_check_all",
    "check_all_text",
    "search_text",
)


class CheckListViewLike(MultiValuesViewLike, Protocol):
    orientation: Orientation


class _WebChoicesRenderer(WebRenderer[MultiValuesViewLike]):
    """A list of check boxes, with a search field and a check-all box, each posting its change.

    A box posts its key and its state, not a flip, and so does the check-all box: a post
    twice leaves the same choice.
    What the user's change alters swaps apart (`_mark_parts`): the check-all box, the list,
    or a drop-down list's summary, never the element the user is on, which keeps its focus.
    A change of the app's swaps the whole.
    """

    is_labelable = False
    _part_marks = ("_dirty_parts", "_is_whole_dirty")

    def __init__(self, view: MultiValuesViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(dict.fromkeys(_CHOICES_ATTRIBUTES, self._mark_dirty))
        #: the parts to swap, unless the whole is
        self._dirty_parts: set[str] = set()
        self._is_whole_dirty = False

    @override
    def _mark_dirty(self, view: MultiValuesViewLike, rendered_object: str, value: Any) -> None:
        self._is_whole_dirty = True
        super()._mark_dirty(view, rendered_object, value)

    def _mark_parts(self, *parts: str) -> None:
        """Swap these parts: "all", "list", or "summary"."""
        # only an event marks parts, inside its request
        self._dirty_parts.update(parts)
        cast("dict[str, WebRenderer[Any]]", _DIRTY.get())[self.widget_id] = self

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        parts, self._dirty_parts = self._dirty_parts, set()
        is_whole, self._is_whole_dirty = self._is_whole_dirty or not oob or not parts, False
        if is_whole:
            return self._whole_html(oob=oob)
        shown = self._view.shown
        renders: dict[str, Callable[..., Markup]] = {
            "all": self._all_html,
            "list": self._list_html,
            "summary": self._summary_html,
        }
        return Markup("").join(
            render(shown, oob=True) for part, render in renders.items() if part in parts
        )

    def _whole_html(self, *, oob: bool) -> Markup:
        return Html('<div {root_attributes}{row_attributes} role="group">{content}</div>').format(
            root_attributes=self._root_attributes(oob=oob),
            row_attributes=self._row_attributes(),
            content=self._content_html(self._view.shown),
        )

    def _content_html(self, shown: ChoicesShown) -> Markup:
        """Render the search field, the check-all box and the list."""
        return Html('<div class="flex flex-col gap-2">{search}{all}{list}</div>').format(
            search=self._search_html(),
            all=self._all_html(shown, oob=False),
            list=self._list_html(shown, oob=False),
        )

    def _post(self, values: Mapping[str, str]) -> Markup:
        """Get the attributes posting an event of the view, without swapping its element back."""
        return Html(' hx-post="/_composeui/widget/{}" hx-vals=\'{}\' hx-swap="none"').format(
            self.widget_id, json.dumps(values)
        )

    def _oob(self, *, oob: bool) -> Markup:
        return Markup(' hx-swap-oob="true"') if oob else Markup()

    def _disabled(self) -> Markup:
        return Markup("") if self.is_enabled else Markup(" disabled")

    def _search_html(self) -> Markup:
        if not self._view.has_search:
            return Markup()
        return Html(
            '<label class="input input-sm w-full">{search_icon}'
            '<input id="{widget_id}-search" type="search" name="search" value="{search}"'
            ' placeholder="{search_text}" aria-label="{search_text}"'
            ' hx-trigger="input changed delay:{delay}ms, search"{post}'
            ' hx-sync="this:queue last" autocomplete="off"{disabled}></label>'
        ).format(
            search_icon=_icon("search"),
            widget_id=self.widget_id,
            search=self._view.search,
            search_text=self._view.search_text,
            delay=SEARCH_DELAY_MS,
            post=self._post({"event": "search"}),
            disabled=self._disabled(),
        )

    def _all_html(self, shown: ChoicesShown, *, oob: bool) -> Markup:
        if not self._view.has_check_all:
            return Html('<span id="{}-all" hidden{}></span>').format(
                self.widget_id, self._oob(oob=oob)
            )
        # partly checked only through the page's script, which reads `data-indeterminate`
        state = {True: " checked", False: "", None: " data-indeterminate"}[shown.all_checked]
        # its own id, so htmx gives it the focus back when it's swapped
        return Html(
            '<label id="{widget_id}-all" class="label cursor-pointer gap-2 text-base-content'
            ' font-medium"{oob}>'
            '<input id="{widget_id}-all-box" type="checkbox"'
            ' class="checkbox checkbox-sm checkbox-primary"'
            ' name="checked" value="on"{state} hx-trigger="change"{post}'
            ' autocomplete="off"{disabled}>{text}</label>'
        ).format(
            widget_id=self.widget_id,
            oob=self._oob(oob=oob),
            state=state,
            post=self._post({"event": "all"}),
            disabled=self._disabled(),
            text=self._view.check_all_text,
        )

    def _box_id(self, key: str) -> str:
        """Get the id of a choice's box: the same as long as its key, for htmx to focus it again.

        After a swap, htmx gives the focus to the element with the id of the one that had it.
        A digest, as a key is any text, and an id holds no space. It keeps a drop-down list
        open, which is open while the focus is in it.
        """
        return f"{self.widget_id}-box-{hashlib.blake2s(key.encode(), digest_size=8).hexdigest()}"

    def _list_html(self, shown: ChoicesShown, *, oob: bool) -> Markup:
        boxes = Markup("").join(
            Html(
                '<label class="label cursor-pointer gap-2 text-base-content">'
                '<input id="{box_id}" type="checkbox" class="checkbox checkbox-sm checkbox-primary"'
                ' name="checked" value="on"{checked} hx-trigger="change"{post}'
                ' autocomplete="off"{disabled}>{label}</label>'
            ).format(
                box_id=self._box_id(key),
                checked=Markup(" checked") if is_checked else Markup(),
                post=self._post({"event": "toggle", "key": key}),
                disabled=self._disabled(),
                label=label,
            )
            for key, label, is_checked in shown.options
        )
        return Html(
            '<div id="{widget_id}-list" class="max-h-96 overflow-y-auto {layout}"{oob}>'
            "{boxes}</div>"
        ).format(
            widget_id=self.widget_id,
            layout=_VERTICAL_CLASS if self.is_vertical() else _HORIZONTAL_CLASS,
            oob=self._oob(oob=oob),
            boxes=boxes,
        )

    def is_vertical(self) -> bool:
        """Get whether the boxes are one above the other: a drop-down list's always are."""
        return True

    def _summary_html(self, _shown: ChoicesShown, *, oob: bool) -> Markup:
        """Render what a closed drop-down list shows: a check list has none."""
        return Markup()

    def _boxes(self) -> dict[str, bool]:
        """Get whether each box shown is checked, by its key."""
        return {key: is_checked for key, _label, is_checked in self._view.shown.options}

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "toggle":
            key, is_checked = form.get("key", ""), "checked" in form
            on_page = {**self._boxes(), key: is_checked}
            with self.stop_refresh():
                is_changed = self._view.select_keys({key: is_checked})
            # the boxes too when they show something else: a stale page, or the app's converter
            is_as_shown = is_changed and self._boxes() == on_page
            self._after_user_change(
                ("all", "summary") if is_as_shown else ("all", "list", "summary"),
                is_changed=is_changed,
            )
        elif event == "all":
            # the box's state as the page showed it change, partly checked to checked: not
            # the server's, which a stale page may not show
            is_checked = "checked" in form
            with self.stop_refresh():
                is_changed = self._view.check_all(is_checked=is_checked)
            # the box clicked stays, holding the focus, unless it shows something else: a stale
            # page, or the app's converter
            is_as_shown = is_changed and self._view.shown.all_checked is is_checked
            parts = ("list", "summary") if is_as_shown else ("all", "list", "summary")
            self._after_user_change(parts, is_changed=is_changed)
        elif event == "search":
            with self.stop_refresh():
                self._view.search = form.get("search", "")
            self._after_user_change(("all", "list"), is_changed=False)
        else:
            super().dispatch(event, form)

    def _after_user_change(self, parts: tuple[str, ...], *, is_changed: bool) -> None:
        self._mark_parts(*parts)
        if is_changed:
            self._view.selected_changed.emit(list(self._view.selected))  # the app's own


class WebCheckListRenderer(_WebChoicesRenderer):
    """A list of check boxes, one above the other or side by side (`orientation`)."""

    _role = "check_list"

    def __init__(self, view: CheckListViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher["orientation"] = self._mark_dirty

    @override
    def is_vertical(self) -> bool:
        return is_vertical(cast("CheckListViewLike", self._view).orientation)


class WebMultiComboBoxRenderer(_WebChoicesRenderer):
    """A drop-down list of check boxes: daisyUI's dropdown, open while the focus is in it."""

    _role = "multi_combobox"

    def __init__(self, view: MultiValuesViewLike) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"empty_text": self._mark_dirty, "count_text": self._mark_dirty}
        )

    @override
    def _whole_html(self, *, oob: bool) -> Markup:
        shown = self._view.shown
        return Html(
            # `data-fit-dropdown`: the page's script keeps the list within the window
            '<div {root_attributes} class="dropdown w-full" data-fit-dropdown>{summary}'
            # as wide as its choices, not as the closed list, which a row without shares
            # makes as narrow as its summary
            '<div tabindex="-1" class="dropdown-content card z-30 mt-2 w-max min-w-full'
            ' max-w-[calc(100vw-2rem)] bg-base-100 p-4 shadow-lg">{content}</div></div>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            summary=self._summary_html(shown, oob=False),
            content=self._content_html(shown),
        )

    @override
    def _summary_html(self, shown: ChoicesShown, *, oob: bool) -> Markup:
        # a div, not a button: daisyUI's dropdown opens as it takes the focus, which a
        # button doesn't take on every browser's click
        return Html(
            '<div id="{widget_id}-summary" tabindex="{tabindex}" role="button"'
            '{row_attributes} class="select w-full{disabled_class}"{oob}>{summary}</div>'
        ).format(
            widget_id=self.widget_id,
            tabindex=0 if self.is_enabled else -1,
            row_attributes=self._row_attributes(),
            disabled_class=Markup("")
            if self.is_enabled
            else Markup(" pointer-events-none opacity-50"),
            oob=self._oob(oob=oob),
            summary=shown.summary,
        )


class WebTreeRenderer(WebRenderer[TreeView]):
    """Nested lists of the nodes, each a button selecting it after an arrow toggling it.

    A click or Enter on a node selects it (`aria-current`), on its arrow expands or
    collapses it (`aria-expanded`); a collapsed node's children are left out. Either way
    the tree is swapped back, each button keeping its own id, its node's position depth
    first. So htmx gives the focus back to the button that had it, as a table's rows do.
    A button posts its node's path: a node a stale page still shows swaps the tree back.

    With a search, the lists come under a search field, and leave out the nodes that it
    doesn't find. What the user's search or click changes swaps the lists alone
    (`_mark_list`), never the search field, which keeps the focus and the text being typed.
    The arrow of a node that the search expands is disabled.
    """

    _role = "tree"
    _part_marks = ("_is_list_dirty", "_is_whole_dirty")

    def __init__(self, view: TreeView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("has_search", "search", "search_text", "clear_search_text", "max_height"),
                self._mark_dirty,
            )
        )
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "nodes",
                    "expanded",
                    "selected",
                    "no_match_text",
                    "done_text",
                    "warning_text",
                    "error_text",
                    "running_text",
                    "queued_text",
                ),
                self._mark_list,
            )
        )
        #: whether to swap the lists alone, unless the whole is
        self._is_list_dirty = False
        #: the search that the lists last showed, None before the first render
        self._is_whole_dirty = False

    @override
    def _mark_dirty(self, view: TreeView, rendered_object: str, value: Any) -> None:
        self._is_whole_dirty = True
        super()._mark_dirty(view, rendered_object, value)

    def _mark_list(self, view: TreeView, rendered_object: str, value: Any) -> None:
        """Swap the lists of a tree with a search, else the whole.

        Not the search field, which an app's change, such as of the nodes as a job ends,
        would swap under the user's typing.
        """
        if not self._view.has_search:
            self._mark_dirty(view, rendered_object, value)
            return
        self._is_list_dirty = True
        dirty = _DIRTY.get()
        if dirty is not None:
            dirty[self.widget_id] = self

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        is_list, self._is_list_dirty = self._is_list_dirty, False
        is_whole, self._is_whole_dirty = self._is_whole_dirty or not oob or not is_list, False
        found = self._view.found
        if not self._view.has_search:
            return Html('<ul {} class="{}"{}>{}</ul>').format(
                self._root_attributes(oob=oob), _TREE_CLASS, self._capped(), self._nodes_html(found)
            )
        if not is_whole:
            return self._list_html(found, oob=True)
        disabled = Markup("") if self.is_enabled else Markup(" disabled")
        search = self._view.search
        return Html(
            '<div {root_attributes} class="flex flex-col gap-2">'
            '<label class="input input-sm w-full">{search_icon}'
            '<input id="{widget_id}-search" type="search" name="search" value="{search}"'
            ' placeholder="{search_text}" aria-label="{search_text}"'
            ' aria-controls="{widget_id}-list" hx-post="/_composeui/widget/{widget_id}"'
            ' hx-trigger="input changed delay:{delay}ms, search"'
            ' hx-vals=\'{{"event": "search"}}\' hx-swap="none" hx-sync="this:queue last"'
            ' autocomplete="off" data-search{disabled}>'
            '<button type="button" class="btn btn-ghost btn-xs btn-circle -me-1"'
            ' aria-label="{clear_label}" title="{clear_label}" data-clear-search'
            "{hidden}{disabled}>\u00d7</button></label>{list}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            search_icon=_icon("search"),
            widget_id=self.widget_id,
            search=search,
            search_text=self._view.search_text,
            delay=SEARCH_DELAY_MS,
            disabled=disabled,
            clear_label=self._view.clear_search_text,
            hidden=Markup(" hidden") if search == "" else Markup(""),
            list=self._list_html(found, oob=False),
        )

    def _list_html(self, found: TreeFound | None, *, oob: bool) -> Markup:
        """Get the lists of the nodes that the search finds, or the line saying it finds none."""
        swap = Markup(' hx-swap-oob="true"') if oob else Markup("")
        if found is not None and len(found.shown) == 0:
            return Html(
                '<p id="{}-list" class="px-3 py-1 text-sm text-base-content/60"{}>{}</p>'
            ).format(self.widget_id, swap, self._view.no_match_text)
        return Html('<ul id="{}-list" class="{}"{}{}>{}</ul>').format(
            self.widget_id, _TREE_CLASS, self._capped(), swap, self._nodes_html(found)
        )

    def _capped(self) -> Markup:
        """Give the lists their `max_height`, and keep their scroll through a swap (`page.js`).

        The key is the search: the nodes of another search show from their top. The page
        compares it, not the renderer, which can render twice for one swap and serves each tab.
        """
        height = self._view.max_height
        if height is None:
            return Markup()
        return Html(' style="{}; overflow-y: auto" data-keep-scroll="{}"').format(
            max_height_style(height), self._view.search
        )

    def _nodes_html(self, found: TreeFound | None) -> Markup:
        positions = {
            path: position for position, (path, _node) in enumerate(walk_tree(self._view.nodes))
        }
        return self._branch_html(self._view.nodes, (), positions, found)

    def _branch_html(
        self,
        nodes: Iterable[TreeNode],
        parent: TreePath,
        positions: Mapping[TreePath, int],
        found: TreeFound | None,
    ) -> Markup:
        disabled = "" if self.is_enabled else " disabled"
        items: list[str] = []
        for node in nodes:
            path = (*parent, node.key)
            if found is not None and path not in found.shown:
                continue
            position, label = positions[path], node.label
            children = ""
            if len(node.children) == 0:
                toggle = Markup('<span class="size-6 shrink-0" aria-hidden="true"></span>')
            else:
                is_opened = found is not None and path in found.opened
                is_expanded = is_opened or path in self._view.expanded
                turn = "" if is_expanded else " -rotate-90"
                # named by its node, which `aria-expanded` says it expands or collapses
                toggle = Html(
                    '<button id="{widget_id}-toggle-{position}" type="button"'
                    ' class="btn btn-ghost btn-xs btn-square"'
                    ' aria-expanded="{lower}" aria-label="{label}"'
                    "{post}{disabled}>"
                    "{chevron_icon}</button>"
                ).format(
                    widget_id=self.widget_id,
                    position=position,
                    lower=str(is_expanded).lower(),
                    label=label,
                    post=self._post("toggle", path, expanded=not is_expanded),
                    # the search shows what it finds
                    disabled=" disabled" if is_opened else disabled,
                    chevron_icon=_icon("chevron", "size-3" + turn),
                )
                if is_expanded:
                    children = Html(
                        '<ul class="ms-3 flex flex-col gap-0.5 border-s border-base-300 ps-1">'
                        "{}</ul>"
                    ).format(self._branch_html(node.children, path, positions, found))
            is_selected = path == self._view.selected
            selected = Markup(' aria-current="true"') if is_selected else ""
            variant = "btn-soft btn-primary" if is_selected else "btn-ghost"
            mark_id = f"{self.widget_id}-mark-{position}"
            described = "" if node.mark is None else Html(' aria-describedby="{}"').format(mark_id)
            items.append(
                Html(
                    '<li><div class="flex items-center gap-1">{toggle}'
                    '<button id="{widget_id}-node-{position}" type="button"'
                    ' class="btn btn-sm {variant} min-w-0 shrink justify-start font-normal"'
                    "{selected}{described}"
                    "{post}{disabled}>{node_content}"
                    "</button></div>{children}</li>"
                ).format(
                    toggle=toggle,
                    widget_id=self.widget_id,
                    position=position,
                    variant=variant,
                    selected=selected,
                    described=described,
                    post=self._post("select", path),
                    disabled=disabled,
                    node_content=self._node_content(node, mark_id),
                    children=children,
                )
            )
        return Markup("").join(items)

    def _node_content(self, node: TreeNode, mark_id: str) -> Markup:
        """Show a node's icon, its label as bold or underlined as it says, then its mark.

        The mark's icon is hidden from screen readers, which read its name (at `mark_id`)
        as the button's description, after the label naming it.
        """
        # a label too long for the pane cut short, the icon and the mark kept whole
        styles = [
            style
            for style, is_on in (("font-bold", node.is_bold), ("underline", node.is_underlined))
            if is_on
        ]
        label = Html('<span class="{}">{}</span>').format(
            " ".join(["truncate", *styles]), node.label
        )
        mark = ""
        if node.mark is not None:
            icon, color = _MARK_ICONS[node.mark]
            text = self._view.mark_text(node.mark)
            mark = Html(
                '<span class="shrink-0 {color}">{icon}</span><span id="{mark_id}"'
                " hidden>{text}</span>"
            ).format(color=color, icon=_icon(icon), mark_id=mark_id, text=text)
        return Html("{file_icon}{label}{mark}").format(
            file_icon=_file_icon(node.icon), label=label, mark=mark
        )

    def _post(self, event: str, path: TreePath, *, expanded: bool = False) -> Markup:
        """Get the attributes posting an event of the node at `path`, without swapping it back."""
        values = {"event": event, "path": json.dumps(list(path))}
        if event == "toggle":
            values["expanded"] = str(expanded).lower()
        return Html(
            """ hx-post="/_composeui/widget/{}" hx-vals='{}'"""
            ' hx-swap="none"'
        ).format(self.widget_id, json.dumps(values))

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        # a disabled tree can't be clicked, nor a tree without a search searched: a post saying
        # otherwise is refused
        if (
            not self.is_enabled
            or event not in ("select", "toggle", "search")
            or (event == "search" and not self._view.has_search)
        ):
            super().dispatch(event, form)
        if event == "search":
            with self.stop_refresh():
                self._view.search = form.get("search", "")
            self._mark_list(self._view, self.widget_id, self._view.search)
            return
        path = self._posted_path(form.get("path", ""))
        found = self._view.found
        if (
            path is None
            or (event == "toggle" and len(self._view.node(path).children) == 0)
            or (event == "toggle" and found is not None and path in found.opened)
        ):
            # a node a stale page still shows, or one the search expands: swap the tree
            # back as it now is
            self._mark_list(self._view, self.widget_id, self._view.nodes)
            return
        if event == "select":
            take_node(self, self._view, path, is_shown=False)
            return
        is_expanded = form.get("expanded") == "true"
        if is_expanded != (path in self._view.expanded):
            take_expanded_node(self, self._view, path, is_expanded=is_expanded, is_shown=False)

    def _posted_path(self, posted: str) -> TreePath | None:
        """Get the path a button posted, if a node of the tree is there."""
        try:
            keys = read_json(posted)
        except ValueError:
            return None
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            return None
        path = tuple(keys)
        return path if path in {path for path, _node in walk_tree(self._view.nodes)} else None
