"""Web backend renderers: each view renders to an HTML fragment swapped in by htmx.

There is no live widget to mutate between requests, so a renderer's rendered object is
just the stable id of its fragment. Changing a view attribute marks the renderer dirty
in a request-scoped set (`collect_dirty`); the route then re-renders every dirty
fragment as an htmx out-of-band swap (`render_dirty`). A change made outside any request,
by a thread handing it over with `call_on_main_thread`, waits in its session's `pending`
for the next response.
"""

from __future__ import annotations

import contextlib
import re
from abc import abstractmethod
from collections import deque
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    ClassVar,
    Final,
    TypeVar,
    cast,
)

from markupsafe import Markup
from typing_extensions import override

from composeui.core._toolicons import HIDE_ICON, SHOW_ICON, TOOL_ICONS
from composeui.core._views.base import is_edited, is_refusing
from composeui.core.backend import RefusingInput, finish_edit
from composeui.core.model import DatabaseVersionError
from composeui.core.renderer import (
    NoRenderedObjectError,
    Renderer,
    RendererContainer,
    ViewLike,
)
from composeui.core.view import (
    EnlargeMixin,
    FormRowView,
    NodeMark,
    View,
)
from composeui.core.webwidget import NO_NEEDS
from composeui.webcore.changes import _DIRTY, collect_dirty
from composeui.webcore.icons import icon_url
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import is_agreed
from composeui.webcore.rendertarget import (
    _RENDER_TARGET,
    RenderTarget,
    call_in_session,
    process_number,
    rendering_into,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from composeui.core.backend import FilledView
    from composeui.core.webwidget import PageNeeds
    from composeui.webcore._renderers.forms import WebFormLabelRenderer
    from composeui.webcore.pagefiles import WebFiles


__all__ = ["OutdatedDataError", "UnknownPlaceError", "WebRenderer", "is_index"]

TView = TypeVar("TView", bound=ViewLike)

_ID_PATTERN = re.compile(r'\sid="([^"]+)"')
# the root attributes of most fragments, formatted at once: a format per attribute and their
# join took a fifth to a quarter of the time to render many plain widgets
_PLAIN_ROOT: Final = Html('id="{}" data-cui="{}"')
_PLAIN_OOB_ROOT: Final = Html('id="{}" hx-swap-oob="true" data-cui="{}"')


class UnsupportedEventError(Exception):
    def __init__(self, renderer: WebRenderer[Any] | None, event: str) -> None:
        """Refuse `event`, for `renderer`, or for no widget when the post names none of them."""
        name = "No widget" if renderer is None else type(renderer).__name__
        super().__init__(f"{name} does not take the event {event!r}")
        #: the widget that refused it, if any
        self.renderer = renderer


class OutdatedDataError(Exception):
    """A view doesn't show the version of the data that its page asks for."""


class UnknownPlaceError(ValueError):
    """A page names a place that its widget's image doesn't have."""


#: no part marked: a widget swaps whole
_WHOLE: Final[Mapping[str, Any]] = {}


def render_dirty(
    dirty: Mapping[str, WebRenderer[Any]],
    *,
    tell_outdated: Callable[[], None] | None = None,
    leaves_out: Callable[[str], bool] = lambda _widget_id: False,
) -> Markup:
    """Render every dirty fragment as an out-of-band swap.

    A fragment already contained in another dirty fragment (e.g. a row inside a group
    that also changed) is dropped, otherwise htmx would swap it twice. So is one not in
    the page (on a page not shown): its page brings it along once shown.

    Drawing a table can read its rows. When an upgraded database refuses them, the page keeps
    the table as it is, and gets the other fragments with what `tell_outdated` changes. Without
    it, the `DatabaseVersionError` is raised.

    `leaves_out` gets the id of each widget whose drawing raises, and tells whether to leave it
    out. Else its error is raised, once the others are drawn.
    """
    fragments: dict[str, Markup] = {}
    is_refused = False
    failure: Exception | None = None
    left_out = () if tell_outdated is None else (DatabaseVersionError,)
    for widget_id, renderer in dirty.items():
        if renderer.is_in_page:
            try:
                # once each: a console's draw gives its new lines only
                fragments[widget_id] = renderer.to_html(oob=True)
            except left_out:
                is_refused = True
            except Exception as error:  # noqa: BLE001 (raised below, once the others are drawn)
                if not leaves_out(widget_id):
                    failure = failure or error
    if failure is not None:
        raise failure
    if is_refused and tell_outdated is not None:
        with collect_dirty() as told:
            tell_outdated()
        fragments.update(
            {widget_id: renderer.to_html(oob=True) for widget_id, renderer in told.items()}
        )
    return _joined(fragments)


def _joined(fragments: Mapping[str, Markup]) -> Markup:
    """Join the fragments that no other one holds."""
    nested: set[str] = set()
    for widget_id, fragment in fragments.items():
        # only a fragment with an `id="` besides its own can hold another: the search of the
        # others' ids took a tenth of the render of a response of form checks
        if fragment.count('id="') > (('id="' + widget_id + '"') in fragment):
            nested.update(found for found in _ID_PATTERN.findall(fragment) if found != widget_id)
    return Markup("").join(
        fragment for widget_id, fragment in fragments.items() if widget_id not in nested
    )


def handle_event(renderer: WebRenderer[Any], event: str, form: Mapping[str, str]) -> Markup:
    """Apply a browser event to `renderer`'s view and return the resulting OOB fragments."""
    with collect_dirty() as dirty:
        renderer.dispatch(event, form)
        return render_dirty(dirty)


class WebRenderer(Renderer[TView, str]):
    #: distinguishes the renderers a `RendererContainer` binds to one same view
    _role: ClassVar[str]
    #: whether a `<label for=...>` can point at the root element (a `<div>` can't)
    is_labelable: ClassVar[bool] = True
    #: whether the page draws it at its end, whatever holds it, as a dialog
    is_drawn_apart: ClassVar[bool] = False
    #: the fields, each a set or a bool, that mark the parts to swap, for a widget that can swap
    #: a part alone, as it now is. Not one that sends what is new, such as a console's lines
    _part_marks: ClassVar[tuple[str, ...]] = ()
    #: whether it draws a part of a form row other than its field, such as its label: the
    #: row's `tooltip` is its field's
    _is_row_part: ClassVar[bool] = False
    #: the scripts and the stylesheets that its HTML needs, for a package's renderer. The page
    #: loads them once it shows an element with the `_root_attributes`
    page_files: ClassVar[WebFiles | None] = None

    def __init__(self, view: TView) -> None:
        super().__init__(view)
        self._target: RenderTarget | None = None
        #: the container drawing this view, if it passes its enabled state on (`is_enabled`)
        self.parent: WebRenderer[Any] | None = None
        #: the renderers this one is the `parent` of
        self.children: list[WebRenderer[Any]] = []
        #: whether its view takes the spare height of a column (`FILL`), set by what draws it:
        #: a tab or a pane fills only in a view that fills, so the page grows only for one
        self.fills = False
        #: its root's attributes as a swap shows it, when shown plainly: kept from its first
        #: swap (`_root_attributes`), not from the page's render. Set here, not first at that
        #: swap: on Python 3.9, a field added later made the fields of each later renderer of
        #: its class larger than this one field of each renderer does
        self._swap_root: Markup | None = None
        self._refresh_dispatcher.update(
            {
                "is_visible": self._mark_dirty,
                "is_enabled": self._refresh_enabled,
            }
        )
        if not self._hides_tooltip:
            self._refresh_dispatcher["tooltip"] = self._mark_dirty
        #: whether the field, outside a form, was last drawn as refusing its value
        self._shows_refusal = False
        if isinstance(cast("object", view), RefusingInput) and not isinstance(view, FormRowView):
            self._refresh_dispatcher["_refused_text"] = self._refresh_refused_text
        # a mixin of views that mypy can't see a view of the type variable take
        if isinstance(cast("object", view), EnlargeMixin):
            self._refresh_dispatcher.update(
                {
                    "can_enlarge": self._mark_dirty,
                    "enlarge_text": self._mark_dirty,
                    "restore_text": self._mark_dirty,
                }
            )

    @property
    def widget_id(self) -> str:
        if self._rendered_object is None:
            raise NoRenderedObjectError
        return self._rendered_object

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            target = _RENDER_TARGET.get()
            if target is None:
                self._rendered_object = f"cui-{process_number()}-{self._role}"
                return
            widget_id = target.widget_id(
                self._view, self._role, is_row_number=self._is_number_of_row
            )
            target.renderers[widget_id] = self
            self._target = target
            self._rendered_object = widget_id
            state = target.kept_state(self, self._view)
            if state is not None:
                self.restore_state(state)
        elif self._target is not None and self._is_dropped:
            # a record's view, new, that holds a view of one gone, or a dialog that its page
            # dropped as it was built: the view is back
            self._come_back()

    def _is_number_of_row(self, number: str) -> bool:
        """Tell whether another renderer of its view, a form row's part, has `number`."""
        return any(
            part.widget_id == f"cui-{number}-{part._role}" and not part._is_dropped  # noqa: SLF001 (a renderer of the same class)
            for part in _own_renderers(cast("View", self._view))
        )

    def _come_back(self) -> None:
        """Take its place in its session again: its view, dropped, is back."""
        target = self._target
        assert target is not None  # dropped from a session only (`_is_dropped`)
        if target.is_freed(self.widget_id) or target.is_taken_from(self):
            # freed with its page, and a copy of its view still holds it: the view itself gets
            # another renderer, with this id, or got it already
            self._rendered_object = f"cui-{target.next_number()}-{self._role}"
            self._swap_root = None
        target.take_back(self)
        self.came_back()

    @property
    def role(self) -> str:
        """What tells its widget from the others of its view, at the end of its id."""
        return self._role

    def kept_state(self) -> object | None:
        """Get what its view's next renderer needs of it, as its page is freed; None for nothing.

        What the view doesn't hold: what the user would lose, what the browser keeps for the
        widget's id, and a result long to make again. It stays in the session's memory until the
        page shows again. Nothing by default: the next renderer draws the view as it is then.
        """
        return None

    def restore_state(self, state: Any) -> None:
        """Take the `kept_state` of its view's renderer before, as it renders.

        The view may have changed since: it drops what no longer fits it, and ends as the
        renderer before would have with the same changes. Nothing by default.
        """

    def data_at(self, name: str, version: str) -> Callable[[], bytes] | None:
        """Get what makes the data that the page's script asks for; None for an unknown name.

        The page gets them at `/_composeui/widget/{id}/data/{name}?version=...`, which only
        reads: change nothing here. The browser can send any name and version, and keeps the
        answer for good: give what the version names, or raise `OutdatedDataError`. The address is
        the same for each session and user of a browser, so the version names all that the
        data are made from, such as a digest of them: never a counter.

        Called under the session's lock, which guards the view and the model: take what the data
        are made from. The call that it gives makes them outside the lock, and reads neither.
        The page gets 404 for None, and 204 for an outdated version. None by default.
        """
        return None

    def text_at(self, query: Mapping[str, str]) -> Callable[[], str] | None:
        """Get what makes the text of a place, where the mouse rests; None for a view without one.

        `query` is what the page's script sends to `/_composeui/widget/{id}/place-text`: the
        place, and the version of the image. Raise `OutdatedDataError` for an image that the view
        no longer shows, and `UnknownPlaceError` for a place that the image lacks. Called as
        `data_at` is. None by default.
        """
        return None

    @property
    def takes_events(self) -> bool:
        """Whether a browser's event may act on the view: enabled and shown, as its page says."""
        return (
            self.is_enabled
            and self._is_view_shown
            and (self.parent is None or self.parent.passes_events(self))
            and self._is_held
        )

    @property
    def has_agreement(self) -> bool:
        """Whether the app agreed to what its scripts need, and those of its containers.

        Else the page shows a message in its place. Apart from `takes_events`, which a renderer
        can write again: the session checks both.
        """
        return (
            self.page_files is None or is_agreed(self.page_files.needs, self._agreed_needs)
        ) and (self.parent is None or self.is_drawn_apart or self.parent.has_agreement)

    @property
    def _agreed_needs(self) -> PageNeeds:
        """Get what the app lets the page's scripts do."""
        return NO_NEEDS if self._target is None else self._target.page_needs

    def passes_events(self, _child: WebRenderer[Any]) -> bool:
        """Tell whether `_child` takes the browser's events itself, not this renderer for it.

        What holds this renderer can refuse them for all that it holds.
        """
        return self.parent is None or self.is_drawn_apart or self.parent.passes_events(self)

    @property
    def _is_view_shown(self) -> bool:
        if not self._view.is_visible:
            return False
        # a dialog open shows over the page, also when the app hid what holds it
        return (
            self.parent is None or self.is_drawn_apart or self.parent._is_view_shown  # noqa: SLF001 (a renderer of the same class)
        )

    @property
    def is_enabled(self) -> bool:
        """Whether the view and every container around it are enabled.

        As disabling a Qt or Textual container disables its children. The container
        swaps whole. So its views come back disabled with it, and so do the dialogs
        drawn apart from it (see `_refresh_enabled`).
        """
        return self._view.is_enabled and (self.parent is None or self.parent.is_enabled)

    def child_is_enabled(self, _child: WebRenderer[Any]) -> bool:
        """Tell whether `_child`'s containers are enabled: this one, and those between.

        For a child drawn apart, as a dialog: a page not built yet adopts those of its
        containers, which have no renderer (see `_BuiltWhenShown`).
        """
        return self.is_enabled

    def follow_view(self) -> None:
        """Find again where the app has the dialog around its view (`follow_child`).

        Before a post acts on it: no renderer hears that the app moved the dialog on a page
        not built yet.
        """
        renderer: WebRenderer[Any] = self
        while renderer.parent is not None:
            renderer.parent.follow_child(renderer)
            renderer = renderer.parent

    def follow_child(self, _child: WebRenderer[Any]) -> None:
        """Give `_child` to the page that its view is in now, if the app moved it there.

        Nothing by default: a container that is built refuses other views.
        """

    @property
    def is_in_page(self) -> bool:
        """Whether the browser's page holds this view's fragment: not on a page or tab not shown."""
        if not self._is_kept:
            return False
        renderer: WebRenderer[Any] = self
        # a dialog is drawn at the end of the page, with its content, whatever holds it
        while renderer.parent is not None and not renderer.is_drawn_apart:
            parent = renderer.parent
            if not parent.shows(renderer):
                return False
            renderer = parent
        return True

    @property
    def _is_kept(self) -> bool:
        """Whether no list or table dropped its view, nor a view around it (`_forget`).

        Its session then resolves its id, and its page holds it: a view that a dropped
        record's code makes, such as a nested list's new item, is the record's too.
        """
        renderer: WebRenderer[Any] | None = self
        while renderer is not None:
            if renderer._is_dropped:  # noqa: SLF001 (a renderer of the same class)
                return False
            renderer = renderer.parent
        return True

    @property
    def _is_held(self) -> bool:
        """Whether it is kept (`_is_kept`), and the app replaced no dialog around it (`holds`).

        For a post: the page still shows a dialog replaced, until its delete goes out.
        """
        renderer: WebRenderer[Any] = self
        while renderer.parent is not None:
            if not renderer.parent.holds(renderer):
                return False
            renderer = renderer.parent
        return self._is_kept

    def holds(self, _child: WebRenderer[Any]) -> bool:
        """Tell whether `_child`'s view is still in this one: not in a page not built yet alone."""
        return True

    @property
    def _is_dropped(self) -> bool:
        """Whether `_forget` took it out of its session, until `_remember` puts it back."""
        target = self._target
        return target is not None and target.renderers.get(self.widget_id) is not self

    def shows(self, _child: WebRenderer[Any]) -> bool:
        """Tell whether the page holds `_child`'s fragment, e.g. a router's page shown."""
        return True

    def _adopt(self, views: Iterable[View]) -> None:
        """Make this renderer the parent of `views`' renderers (see `is_enabled`).

        Raises `ValueError` for a view of another session (`check_session`).
        """
        for view in views:
            renderer: Any = view.renderer
            if renderer is None:  # e.g. on a page not built yet (see `_BuiltWhenShown`)
                continue
            children = renderer.renderers if isinstance(renderer, RendererContainer) else [renderer]
            for child in children:
                if isinstance(child, WebRenderer) and child not in self.children:
                    child.check_session(self._target)
                    if child.parent is not None and self._target is not None:
                        self._target.shared.add(child)
                    child.parent = self
                    self.children.append(child)

    def check_session(self, target: RenderTarget | None) -> None:
        """Raise `ValueError` unless `target` is the session that rendered it.

        Its view would show there what the other session's user does, and refuse every post.
        """
        if self._target is not target:
            msg = (
                f"A {type(self._view).__name__} is shown in another web session: a view belongs to"
                " one main view. Build one for each main view, as a `child(...)` field does."
            )
            raise ValueError(msg)

    def leave_children(self) -> None:
        """Stop being the parent of its children, which another renderer may adopt."""
        for child in self.children:
            if child.parent is self:  # else adopted since by another
                child.parent = None
        self.children.clear()

    def _forget(self, views: Iterable[View]) -> None:
        """Drop the renderers of `views`, whose records are gone, from this one and the session.

        The app may keep a view and give it back (`_remember`): its renderers stay its own,
        and so do their changes waiting to be sent, which go out if it comes back in time.
        """
        for child in _shown_renderers(views):
            child.left_page()
            if child in self.children:
                self.children.remove(child)
                # a view that the app keeps would else keep this renderer, freed with its page
                child.parent = None
            if self._target is not None:
                self._target.drop(child)

    def _remember(self, views: Iterable[View]) -> None:
        """Register again the renderers of `views` that `_forget` dropped: they came back.

        As an app's `build_item` that gives a view it kept does: the page shows it again,
        with the same ids, which no other view took.
        """
        # a form row's view has a renderer per part
        back = [
            view
            for view in views
            if any(renderer._is_dropped for renderer in _own_renderers(view))  # noqa: SLF001 (a renderer of this backend)
        ]
        for child in _shown_renderers(back):
            child._come_back()  # noqa: SLF001 (a renderer of this backend)

    def left_page(self) -> None:
        """Leave the page with the next response: its view's record is gone (`_forget`).

        Nothing by default: its record's fragment, removed, takes it along.
        """

    def came_back(self) -> None:
        """Take its place in the page again: its view came back to its list (`_remember`).

        Nothing by default: its list's answer sends it with its record.
        """

    def page_sent(self) -> None:
        """Take its change as sent: the whole page goes out, in place of its fragment.

        Nothing by default: a fragment shows the view as it is when it goes out.
        """

    def page_loads(self) -> None:
        """Forget what only the page being replaced showed: the browser loads the whole page.

        Nothing by default. A number or date field forgets the text half typed, which no edit of
        the new page would finish, and shows its value.
        """

    @override
    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        call_in_session(self._target, callback)

    def _url(self, path: str) -> str:
        """Get `path`, an address of the backend, naming the session's tab if it has one.

        For a request that the page sends without its headers, such as an image's or a link's
        (`RenderTarget.url`).
        """
        return path if self._target is None else self._target.url(path)

    def _resource_url(self, path: str) -> str:
        """Get `path`, an address of the backend, naming the session's page and tab.

        For a link that only reads a file of the view, such as a download's: its route
        refuses another page's (`RenderTarget.resource_url`).
        """
        return path if self._target is None else self._target.resource_url(path)

    def _in_session(self) -> contextlib.AbstractContextManager[None]:
        """Register the renderers built in the block into this one's session, if it has one."""
        return contextlib.nullcontext() if self._target is None else rendering_into(self._target)

    @abstractmethod
    def to_html(self, *, oob: bool = False) -> Markup:
        """Render the view's fragment; `oob` marks it as an htmx out-of-band swap."""

    def work_before(
        self, _event: str, _form: Mapping[str, str]
    ) -> Callable[[], Callable[[], None]] | None:
        """Get the long work of an event, to do outside the session's lock; None: none.

        What the work gives applies the event in place of `dispatch`, under the lock again: the
        view may have changed meanwhile.
        """
        return None

    def changed_parts(self) -> Mapping[str, Any]:
        """Get the marks of the parts to swap next, which `show_again` takes; empty: the whole."""
        return {name: getattr(self, name) for name in self._part_marks}

    def show_again(self, parts: Mapping[str, Any] = _WHOLE) -> None:
        """Send the widget again, as the page lost the answer that may have brought it.

        With the `parts` that the answer brought (`changed_parts`), those alone: the whole would
        replace a search that the user goes on typing.
        """
        if len(parts) == 0:
            self._mark_dirty(self._view, self.widget_id, None)
            return
        for name, value in parts.items():
            setattr(self, name, getattr(self, name) | value)
        # only an answer sends parts again, as it collects what changed
        cast("dict[str, WebRenderer[Any]]", _DIRTY.get())[self.widget_id] = self

    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        """Apply a browser `event` (with its submitted `form` fields) to the view."""
        raise UnsupportedEventError(self, event)

    def _root_attributes(self, *, oob: bool) -> Markup:
        """Get the attributes of the fragment's root tag, kept even when hidden for later swaps.

        Its ``data-cui``, the kind of widget, is what an app's stylesheet selects it by
        (`WebStyle`): it stays when the markup changes.
        """
        title = self._title()
        self._shows_refusal = self._is_refusing
        if (
            self._view.is_visible
            and not title
            and not self._can_enlarge
            and not self._shows_refusal
            and self.page_files is None
        ):
            if not oob:
                return _PLAIN_ROOT.format(self.widget_id, self._role)
            # made of its id and role, which never change: a fragment swapped once, such as a
            # check's message, is often swapped again. Not before its first swap: the page
            # draws every widget once, and keeping each one's would cost each session memory
            if self._swap_root is None:
                self._swap_root = _PLAIN_OOB_ROOT.format(self.widget_id, self._role)
            return self._swap_root
        attributes: list[Markup] = [Html('id="{}"').format(self.widget_id)]
        if not self._view.is_visible:
            attributes.append(Markup("hidden"))
        if oob:
            attributes.append(Markup('hx-swap-oob="true"'))
        attributes.append(Html('data-cui="{}"').format(self._role))
        if title:
            attributes.append(Html('title="{}"').format(title))
        if self._shows_refusal:
            attributes.append(Markup("data-refused"))
        if self._can_enlarge:
            # what the page's script lifts over the page (`page.js`)
            attributes.append(Markup("data-enlargeable"))
        if self.page_files is not None:
            name = type(self._view).__name__
            attributes.append(
                self.page_files.attribute(name, self._agreed_needs, cast("View", self._view).tr)
            )
        return Markup(" ").join(attributes)

    @property
    def _hides_tooltip(self) -> bool:
        """Whether it leaves the view's `tooltip` to another renderer: a row's to its field."""
        return self._is_row_part and isinstance(self._view, FormRowView)

    def _title(self) -> str:
        """Get the root tag's ``title``, the view's `tooltip`; empty for none."""
        return "" if self._hides_tooltip else self._view.tooltip

    def _refresh_refused_text(self, view: TView, rendered_object: str, _value: str) -> None:
        # not as the user types, which would reset the caret: the page's script takes the mark
        # away, and `_finish_edit` draws the field again
        if not is_edited(view):
            self._mark_dirty(view, rendered_object, None)

    def _finish_edit(self) -> None:
        """Check the field as the user leaves it, and show the mark outside a form."""
        finish_edit(self._view)
        if self._shows_refusal or self._is_refusing:
            self._mark_dirty(self._view, self.widget_id, None)

    @property
    def _is_refusing(self) -> bool:
        """Whether the field, outside a form, shows as invalid; a row does it in one."""
        return self.has_attr("_refused_text") and is_refusing(self._view)

    @property
    def _can_enlarge(self) -> bool:
        view: object = self._view
        return isinstance(view, EnlargeMixin) and view.can_enlarge

    def _enlarge_html(self) -> Markup:
        """Get the button enlarging the view (`EnlargeMixin`); nothing unless it can.

        The page's script enlarges the view and gives the button its other text: the server
        never knows that the view is enlarged.
        """
        if not self._can_enlarge:
            return Markup()
        view = cast("EnlargeMixin", self._view)
        return Html(
            '<button type="button" class="btn btn-ghost btn-xs" data-enlarge'
            ' data-enlarge-text="{enlarge}" data-restore-text="{restore}">{enlarge}</button>'
        ).format(enlarge=view.enlarge_text, restore=view.restore_text)

    @property
    def label_target(self) -> str | None:
        """Get the id of the element that a row's `<label for>` names: None for none.

        Its root, by default, when `is_labelable`. A field drawn in a frame of its own, such
        as a number field with a unit, names its `<input>`.
        """
        return self.widget_id if self.is_labelable else None

    def _row_attributes(self, *, described_by: tuple[str, ...] = ()) -> Markup:
        """ARIA links from a field to what describes it, and from a form row's to its label.

        The field is described by `described_by`, such as its unit, then in a row by the
        row's help, if any, and its log, read out with the field. It is `aria-invalid` while
        the log shows an error (the page script keeps that in step when only the log is
        swapped, see `page.js`). A field a `<label for>` can't name, a radio group or a
        checkbox, is labelled by the row's label instead. So is a field in a frame of its own,
        such as a number's with a unit: the unit is a `<label for>` too, which some browsers
        would read out in the field's name.
        """
        attributes: list[Markup] = []
        label_id, row_descriptions = self._row_ids()
        descriptions = (*described_by, *row_descriptions)
        if descriptions:
            attributes.append(Html('aria-describedby="{}"').format(" ".join(descriptions)))
        if self._is_row_invalid or self._is_refusing:
            attributes.append(Markup('aria-invalid="true"'))
        if self.label_target != self.widget_id and label_id is not None:
            attributes.append(Html('aria-labelledby="{}"').format(label_id))
        return Markup("").join(Html(" {}").format(attribute) for attribute in attributes)

    def _row_ids(self) -> tuple[str | None, tuple[str, ...]]:
        """Get the ids of the row's label, None without a text, and of its help and its log."""
        log = self._row_renderer("log")
        # a row's label is a form label's: a cast, so the base names no renderer at run time
        label = cast("WebFormLabelRenderer | None", self._row_renderer("label"))
        if log is None or label is None:
            return None, ()
        return (
            label.text_id if label.has_text() else None,
            (label.help_id, log.widget_id) if label.has_help() else (log.widget_id,),
        )

    @property
    def _is_row_invalid(self) -> bool:
        """Whether the view is a form row whose field shows as invalid."""
        return isinstance(self._view, FormRowView) and self._view.is_invalid

    def _row_renderer(self, part: str) -> WebRenderer[Any] | None:
        """Get another renderer of the view's row, e.g. its "log"; None for a view outside a row."""
        container = self._view.renderer  # type: ignore[attr-defined]
        if not isinstance(container, RendererContainer):
            return None
        renderer = container.get_renderer(part)  # every row has each part
        assert isinstance(renderer, WebRenderer)  # a row's part, rendered by this backend
        return renderer

    def _refresh_enabled(self, view: TView, rendered_object: str, value: Any) -> None:
        self._mark_dirty(view, rendered_object, value)
        # the dialogs below, drawn at the end of the page rather than in this fragment
        dirty = _DIRTY.get()
        descendants = list(self.children)
        while dirty is not None and len(descendants) > 0:
            descendant = descendants.pop()
            descendants.extend(descendant.children)
            if descendant.is_drawn_apart:
                dirty[descendant.widget_id] = descendant

    def _mark_dirty(self, _view: TView, _rendered_object: str, _value: Any) -> None:
        dirty = _DIRTY.get()
        if dirty is not None:
            dirty[self.widget_id] = self


#: the digits of an index at most: `int` refuses more than 4,300 of them, or takes long with them on
#: a release of Python 3.9 or 3.10 from before that limit
_MAX_INDEX_DIGITS: Final = 18


def is_index(text: str) -> bool:
    """Tell whether a posted text is an index, which `int` reads; a crafted one can be any text.

    The caller still checks that the index is in its range.
    """
    # ASCII: `int` refuses other digits, such as "²", which `isdigit` takes
    return text.isascii() and text.isdigit() and len(text) <= _MAX_INDEX_DIGITS


def link_attributes(address: str) -> Markup:
    """Get the attributes of a link of the app to `address`, a page's (`LinkView.address`).

    A plain click shows the page in the tab: `page.js` triggers the link's htmx post
    (``cui-follow``). With a key held, or a middle click, the browser opens the address,
    in a new tab or window.
    """
    return Html(' href="{}" data-cui-link hx-trigger="cui-follow"').format(address)


#: a part that scrolls keeps its scroll through a swap (`page.js`), if its new element has the
#: same key, its value: here, none
KEEP_SCROLL: Final = Markup(" data-keep-scroll")


def max_height_style(height: int) -> Markup:
    """Get the style of a view's `max_height`, a scrolling part's most height.

    An inline style, over the part's own classes, which an enlarged view's rule lifts
    (`!important`, app.css).
    """
    return Html("max-height: {}px").format(int(height))


def _file_types(extensions: dict[str, tuple[str, ...]]) -> list[str]:
    """Get the file types a picker offers, e.g. [".md", ".markdown"]; empty for any."""
    return list(dict.fromkeys(t.lower() for ts in extensions.values() for t in ts))


def _shown_renderers(views: Iterable[View]) -> list[WebRenderer[Any]]:
    """Get the renderers that rendered `views` and the views under them on the web."""
    shown: list[WebRenderer[Any]] = []
    views_left: deque[View] = deque(views)
    while len(views_left) > 0:
        view = views_left.popleft()
        views_left.extend(view.children_views)
        shown.extend(_own_renderers(view))
    return shown


def _own_renderers(view: View) -> list[WebRenderer[Any]]:
    """Get the renderers that rendered `view` itself on the web: a form row's, one per part."""
    renderer: Any = view.renderer
    renderers = renderer.renderers if isinstance(renderer, RendererContainer) else [renderer]
    # not a view this backend doesn't render, nor one never rendered
    return [
        child
        for child in renderers
        if isinstance(child, WebRenderer) and child._rendered_object is not None  # noqa: SLF001 (a renderer of this backend)
    ]


def _is_shown(view: View) -> bool:
    """Tell whether this backend shows `view`: with a renderer of its own, or as a form row."""
    return isinstance(view.renderer, WebRenderer) or (
        isinstance(view, FormRowView) and isinstance(view.renderer, RendererContainer)
    )


def _view_html(view: View) -> Markup:
    """Get `view`'s HTML in a layout; a form row's anywhere, as a form shows it.

    A dialog's is none: the main renderer draws it at the end of the page, whatever holds it.
    """
    renderer = view.renderer
    if isinstance(renderer, WebRenderer) and renderer.is_drawn_apart:
        return Markup()
    if isinstance(view, FormRowView) and isinstance(renderer, RendererContainer):
        parts = ["label", "field", "log"]
        # field right before log: the page's stylesheet marks a field followed by an error
        return Html('<div data-cui="row" class="flex flex-col gap-1">{}</div>').format(
            Markup("").join(_fragment(renderer.get_renderer(part)) for part in parts)
        )
    return _fragment(renderer)


def _column_html(views: Iterable[View], filled: FilledView | None) -> Markup:
    """Get the HTML of a column's shown `views`, `filled` taking its spare height (`FILL`).

    The filled view is in a box of its own (`cui-fill`), which stays when the view is swapped:
    the stylesheet makes each element from the window down to it a column that grows.
    """
    parts: list[Markup] = []
    for view in views:
        if not _is_shown(view):
            continue
        renderer = view.renderer
        if filled is not None and view is filled.view and isinstance(renderer, WebRenderer):
            renderer.fills = True
            parts.append(
                Html('<div class="cui-fill has-[>[hidden]]:hidden" data-fill{}>{}</div>').format(
                    Markup()
                    if filled.minimum_height is None
                    else Html(' data-fill-minimum style="min-height: {}px"').format(
                        filled.minimum_height
                    ),
                    _view_html(view),
                )
            )
        else:
            parts.append(_view_html(view))
    return Markup("").join(parts)


def _fragment(renderer: Any) -> Markup:
    return renderer.to_html() if isinstance(renderer, WebRenderer) else Markup()


#: a header button's icon, by the kind of action it runs (Lucide's, inlined: no CDN)
_ICONS: Final[dict[str, str]] = {
    # a chart's toolbar, as on Qt
    **{name: Html(drawing) for name, drawing in TOOL_ICONS.items()},
    "show": Html(SHOW_ICON),
    "hide": Html(HIDE_ICON),
    "new": Markup('<path d="M12 5v14M5 12h14"/>'),
    "open": Markup(
        '<path d="M12 15V3M7 8l5-5 5 5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
    ),
    "save": Markup(
        '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
    ),
    "copy": Markup(
        '<rect width="14" height="14" x="8" y="8" rx="2"/>'
        '<path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>'
    ),
    "more": Markup(
        '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/>'
        '<circle cx="19" cy="12" r="1"/>'
    ),
    "chevron": Markup('<path d="m6 9 6 6 6-6"/>'),
    "search": Markup('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'),
    "help": Markup(
        '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/>'
        '<path d="M12 17h.01"/>'
    ),
    "pencil": Markup(
        '<path d="M21.17 6.81a1 1 0 0 0-3.98-3.98L3.84 16.17a2 2 0 0 0-.5.83l-1.32'
        ' 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/><path d="m15 5 4 4"/>'
    ),
    "sidebar": Markup('<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>'),
    "calendar": (
        Markup(
            '<rect x="3" y="4" width="18" height="18" rx="2"/>'
            '<path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>'
        )
    ),
    "parent": Markup('<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>'),
    "folder": Markup(
        '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0'
        ' 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>'
    ),
    "file": Markup(
        '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
        '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
    ),
    "reload": Markup(
        '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>'
    ),
    "circle-check": Markup('<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>'),
    "circle-alert": Markup(
        '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>'
    ),
    "circle-x": Markup('<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>'),
    "loader-circle": Markup('<path d="M21 12a9 9 0 1 1-6.219-8.56"/>'),
    "clock": Markup('<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>'),
    "x": Markup('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>'),
    # a drop area's: an arrow up out of the logo's empty slot
    "upload": Markup(
        '<rect x="3" y="3" width="18" height="18" rx="5"/><path d="M12 16V8"/>'
        '<path d="m8.5 11.5 3.5-3.5 3.5 3.5"/>'
    ),
}

#: a tree node's mark: its icon and its color, as a log's are colored
_MARK_ICONS: Final = {
    NodeMark.DONE: ("circle-check", "text-success"),
    NodeMark.WARNING: ("circle-alert", "text-warning"),
    NodeMark.ERROR: ("circle-x", "text-error"),
    # still where the user asks for less motion (`motion-safe`)
    NodeMark.RUNNING: ("loader-circle", "text-info motion-safe:animate-spin"),
    NodeMark.QUEUED: ("clock", "text-base-content/60"),
}


def _icon(name: str, size: str = "size-4") -> Markup:
    return Html(
        '<svg class="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
        ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        "{}</svg>"
    ).format(size, _ICONS[name])


def _file_icon(icon: str | None) -> Markup:
    """Show a view's icon file, e.g. an action's, or nothing without one (see `icons.py`).

    An SVG is drawn in the text's color, as the built-in icons are, so it follows the
    theme: only its shape counts. Any other image shows as it is.
    """
    url = None if icon is None else icon_url(icon)
    if url is None:
        return Markup()
    if url.endswith(".svg"):
        mask = f"url('{url}') center / contain no-repeat"
        return Html(
            '<span aria-hidden="true" class="size-4 shrink-0 bg-current"'
            ' style="mask: {}; -webkit-mask: {}"></span>'
        ).format(mask, mask)
    return Html(
        '<img src="{}" alt="" aria-hidden="true" class="size-4 shrink-0 object-contain">'
    ).format(url)
