"""The web renderers of containers: rows, columns, panes, grids, lists, tabs, pages."""

from __future__ import annotations

import contextlib
import itertools
import logging
import math
import weakref
from abc import abstractmethod
from collections import deque
from typing import TYPE_CHECKING, Any, Final, TypeVar

from markupsafe import Markup
from typing_extensions import assert_never, override

from composeui.core._views.base import may_fill
from composeui.core.backend import filled_view, filled_views, take_expanded, take_lengths, take_tab
from composeui.core.registry import RendererType
from composeui.core.view import (
    Align,
    DialogView,
    ExpanderView,
    FormRowView,
    GridView,
    HorizontalView,
    ListView,
    Orientation,
    PageView,
    SplitterView,
    TabPage,
    TabView,
    Tone,
    VerticalView,
    View,
)
from composeui.webcore.changes import _DIRTY
from composeui.webcore.markup import Html

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from composeui.webcore.rendertarget import FieldPath

from composeui.webcore.rendertarget import process_number
from composeui.webcore.webrenderer import (
    UnsupportedEventError,
    WebRenderer,
    _column_html,
    _is_shown,
    _own_renderers,
    _view_html,
)

LOGGER = logging.getLogger("COMPOSEUI")

TBuilt = TypeVar("TBuilt", bound=View)
TLayout = TypeVar("TLayout", bound="HorizontalView | VerticalView | GridView")


class _BuiltWhenShown(WebRenderer[TBuilt]):
    """A page or a tab whose views are built the first time it's shown, as Qt's are.

    So an app's many pages and tabs don't weigh on each session, in memory and in the time
    of its first page. Its views exist from the start: the app reads and sets any of them,
    and a view built later shows its state then. Until built, it adopts the dialogs inside its
    views, which the app opens whatever is shown: they follow its enabled state, and that of
    the views around them, which have no renderer yet.
    """

    def __init__(self, view: TBuilt) -> None:
        super().__init__(view)
        #: whether its views are built; `defer` leaves them until `build`
        self.is_built = True
        #: the dialogs it adopted until the views around them are built, each with these views,
        #: the outermost first (see `follow_child`). Weak: the app may replace such a view, and
        #: the session then removes the uploads that it alone showed
        self._waiting: dict[WebRenderer[Any], tuple[weakref.ref[View], ...]] = {}
        #: the path of its view's field, which its build walks alone; None for a view in
        #: no field, whose views take numbers of the counter
        self._field_path: FieldPath | None = None

    @abstractmethod
    def _content_views(self) -> list[View]:
        """Get the views it shows, in order."""

    @override
    def render(self) -> None:
        super().render()
        path = None if self._target is None else self._target.field_path(self._view)
        if path is not None:  # else in no field, or rendered again, outside a render pass
            self._field_path = path
        if self.is_built:  # else `defer` takes its dialogs, and `build` the others
            self._adopt(self._content_views())

    def defer(self) -> None:
        """Leave its views unbuilt until `build`, adopting the dialogs inside them meanwhile."""
        self.is_built = False
        self._take_dialogs()

    def _take_dialogs(self) -> None:
        """Adopt the dialogs inside its views, which nothing holds, until `build`."""
        for dialog, around in _dialogs_with_views_around(self._view):
            renderer = dialog.renderer
            if isinstance(renderer, WebRenderer) and renderer.parent is None:
                self._take(renderer, around)

    def _take(self, dialog: WebRenderer[Any], around: Iterable[View]) -> None:
        """Adopt `dialog` until the views `around` it are built."""
        dialog.parent = self
        self.children.append(dialog)
        self._waiting[dialog] = tuple(weakref.ref(view) for view in around)

    @override
    def child_is_enabled(self, child: WebRenderer[Any]) -> bool:
        # as `follow_child` found them last: each widget in a dialog asks, as it is drawn
        around = [ref() for ref in self._waiting.get(child, ())]
        return self.is_enabled and all(view is None or view.is_enabled for view in around)

    @override
    def follow_child(self, child: WebRenderer[Any]) -> None:
        if child in self._waiting and not self._is_in_place(child):
            self._hand_over([child])

    @override
    def holds(self, child: WebRenderer[Any]) -> bool:
        # else the app replaced the dialog, or deleted its record: `build` drops it
        return child not in self._waiting or self._is_in_place(child)

    def _is_in_place(self, waiting: WebRenderer[Any]) -> bool:
        """Tell whether the dialog of `waiting` is still in the views that were around it."""
        around = [ref() for ref in self._waiting[waiting]]
        path = [self._view, *around, waiting._view]  # noqa: SLF001 (a renderer of this backend)
        return all(
            outer is not None and any(view is inner for view in outer.children_views)
            for outer, inner in zip(path, path[1:])
        )

    def _hand_over(self, moved: list[WebRenderer[Any]]) -> None:
        """Give each dialog of `moved` to the page or the tab not built yet that holds it now.

        This one, if the app put it in other views of its own.
        """
        if len(moved) == 0:
            return  # no walk of the app's views
        root = self._view if self._target is None else self._target.root_view
        places = {
            id(dialog): (root, *around) for dialog, around in _dialogs_with_views_around(root)
        }
        for renderer in moved:
            around = places.get(id(renderer._view), ())  # noqa: SLF001 (a renderer of this backend)
            for index, view in enumerate(around):
                holder = view.renderer
                if isinstance(holder, _BuiltWhenShown) and not holder.is_built:
                    self._leave(renderer)
                    holder._take(renderer, around[index + 1 :])  # noqa: SLF001 (a renderer of this class)
                    break

    def _leave(self, dialog: WebRenderer[Any]) -> None:
        self.children.remove(dialog)
        del self._waiting[dialog]
        dialog.parent = None

    def build(self) -> None:
        """Build its views into its session, once: the router or the tabs show it.

        One that raises, such as for a view of another session, leaves it as it was, not
        built: the session goes on, and it is built again the next time it's shown.

        Its views freed with their page (`WebPageRenderer.free`) get their ids back, and what
        their renderers kept.
        """
        if self.is_built:
            return
        self.is_built = True
        self._release_dialogs()
        target, path = self._target, self._field_path
        pages = [page for page in self._pages() if len(page.freed_views) > 0]
        try:
            # its views in fields take their field's number, as at the session's start
            with (
                self._in_session(),
                contextlib.nullcontext()
                if target is None or path is None
                else target.numbering_fields((self._view, path)),
                contextlib.nullcontext() if target is None else target.claiming(pages),
            ):
                for view in self._content_views():
                    view.render(RendererType.WEB)
            self._adopt(self._content_views())
        except BaseException:
            self._unbuild()
            raise
        for page in pages:
            page.let_go_of_built()

    def _pages(self) -> Iterator[WebPageRenderer]:
        """Get the pages around its views, itself first: they keep the views freed with them."""
        renderer: WebRenderer[Any] | None = self
        while renderer is not None:
            if isinstance(renderer, WebPageRenderer):
                yield renderer
            renderer = renderer.parent

    def _unbuild(self) -> None:
        """Take down what a build that raised made: the views are as they were before it."""
        target = self._target
        assert target is not None  # only a session builds a page apart
        # any of its views may be on another page too: the build stopped before it adopted some
        for view, renderers in self._take_down(is_built=False):
            for renderer in renderers:
                # gone already when a copy of the view, in the page too, holds its renderer
                target.renderers.pop(renderer.widget_id, None)
            view._drop_renderer()  # noqa: SLF001 (View's hook for this)
        self.defer()

    def _take_down(self, *, is_built: bool) -> Iterator[tuple[View, list[WebRenderer[Any]]]]:
        """Get each of its views rendered, with its renderers, left by the others, to take down.

        Not its dialogs, nor a view that the session shows elsewhere too, whose renderers stay.
        """
        views = [
            (view, _own_renderers(view))
            for view in _views_apart_from_dialogs(self._content_views())
        ]
        kept = self._kept_elsewhere(
            {renderer for _view, renderers in views for renderer in renderers}, is_built=is_built
        )
        self.leave_children()
        for view, renderers in views:
            if len(renderers) > 0 and not any(renderer in kept for renderer in renderers):
                for renderer in renderers:
                    renderer.leave_children()
                yield view, renderers
        for renderer, holder in kept.items():
            renderer.parent = holder

    def _kept_elsewhere(
        self, renderers: set[WebRenderer[Any]], *, is_built: bool
    ) -> dict[WebRenderer[Any], WebRenderer[Any] | None]:
        """Get those of `renderers`, under it, that the session shows elsewhere too.

        Each with what holds it there: None for one in a field of the main view, which no
        renderer adopts, or of another session (`check_session`). Once built, its views lead to
        it by their `parent`, and only those that a second renderer adopted
        (`RenderTarget.shared`) need the search of the session's renderers.
        """
        target = self._target
        assert target is not None  # only a session builds a page apart
        kept: dict[WebRenderer[Any], WebRenderer[Any] | None] = {
            renderer: renderer.parent
            for renderer in renderers
            if (
                renderer.parent is not self and renderer.parent not in renderers
                if is_built
                else renderer._target is not target  # noqa: SLF001 (a renderer of this backend)
            )
        }
        kept.update(
            (renderer, None)
            for view in target.root_view.children_views
            for renderer in _own_renderers(view)
            if renderer in renderers
        )
        if not is_built or any(renderer in target.shared for renderer in renderers):
            for outer in target.renderers.values():
                if outer is not self and outer not in renderers:
                    kept.update((child, outer) for child in outer.children if child in renderers)
        left = list(kept)
        while len(left) > 0:  # and what they hold
            outer = left.pop()
            inside = [child for child in outer.children if child not in kept]
            kept.update((child, outer) for child in inside)
            left.extend(inside)
        return kept

    def _release_dialogs(self) -> None:
        """Leave the dialogs it adopted to the views around them, which adopt them now.

        Or to a tab not built yet, as `defer` does, or to the page that the app moved them to.
        One in no view now, replaced or whose record is deleted, leaves the session and the page.
        """
        for renderer in list(self._waiting):
            if renderer.parent is not self:  # adopted since, by a render again of its views
                self.children.remove(renderer)
                del self._waiting[renderer]
        here = {id(dialog) for dialog, _around in _dialogs_with_views_around(self._view)}
        moved = [r for r in self._waiting if id(r._view) not in here]  # noqa: SLF001 (renderers of this backend)
        self._hand_over(moved)
        gone = [renderer._view for renderer in moved if renderer in self._waiting]  # noqa: SLF001 (renderers of this backend)
        for renderer in list(self._waiting):
            self._leave(renderer)
        self._forget(gone)


def _views_apart_from_dialogs(views: Iterable[View]) -> Iterator[View]:
    """Walk `views` and the views under them, each outer one first, but the dialogs."""
    left: deque[View] = deque(views)
    while len(left) > 0:
        view = left.popleft()
        if not isinstance(view, DialogView):
            yield view
            left.extend(view.children_views)


def _dialogs_with_views_around(view: View) -> Iterator[tuple[DialogView, tuple[View, ...]]]:
    """Find the dialogs under `view`, as `dialogs_in`, each with the views between the two."""
    found: deque[tuple[View, tuple[View, ...]]] = deque([(view, ())])
    while len(found) > 0:
        outer, around = found.popleft()
        for child in outer.children_views:
            if isinstance(child, DialogView):
                yield child, around
            else:
                found.append((child, (*around, child)))


class WebPageRenderer(_BuiltWhenShown[PageView]):
    """A page's views in a column, like the main view's own.

    Once the user left it for enough others, its router frees its views' renderers (`free`),
    and builds them again as it shows: the views keep what the app and the user set.
    """

    _role = "page"

    def __init__(self, view: PageView) -> None:
        super().__init__(view)
        #: the views freed, until they are built again: those in a tab or a page under it too.
        #: They keep the numbers of their ids (`WEB_KEY`), which a copy of one has too: only
        #: the views here take them back
        self.freed_views: tuple[View, ...] = ()
        #: what their renderers kept (`WebRenderer.kept_state`), by the view's `id()` and the
        #: renderer's role
        self.kept_states: dict[tuple[int, str], object] = {}

    def free(self) -> None:
        """Free the renderers of its views, as if it was not built yet: the user left it.

        Its dialogs stay, which the app opens whatever is shown, and so does a view that another
        page shows too. A view's post then reloads its page (`WebSession`).
        """
        target = self._target
        assert target is not None  # its router's session frees it
        freed = list(self.freed_views)
        for view, renderers in self._take_down(is_built=True):
            view._drop_renderer()  # noqa: SLF001 (View's hook for this)
            for renderer in renderers:
                target.free(renderer)
            if renderers[0]._view is not view:  # noqa: SLF001 (a renderer of this backend)
                continue  # a copy of a view, which holds the view's renderer: the id is the view's
            freed.append(view)
            for renderer in renderers:
                try:
                    state = renderer.kept_state()
                except Exception:
                    # of another package's widget, perhaps: the page is freed all the same, and
                    # the user's answer goes out
                    LOGGER.exception("%s lost what it keeps as its page is freed", renderer.role)
                    state = None
                if state is not None:
                    self.kept_states[id(view), renderer.role] = state
                if isinstance(renderer, WebPageRenderer):  # of a router in this page
                    freed += renderer.freed_views
                    self.kept_states.update(renderer.kept_states)
        self.freed_views = tuple(freed)
        self.defer()

    def let_go_of_built(self) -> None:
        """Forget the views freed that are built again, or no longer in the page.

        Not those of a tab or a page under it that isn't shown yet.
        """
        here = {id(view) for view in _views_apart_from_dialogs(self._content_views())}
        self.freed_views = tuple(
            view for view in self.freed_views if view.renderer is None and id(view) in here
        )
        left = {id(view) for view in self.freed_views}
        self.kept_states = {
            (view_id, role): state
            for (view_id, role), state in self.kept_states.items()
            if view_id in left
        }

    @override
    def _content_views(self) -> list[View]:
        return self._view.content_views

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        content = _column_html(
            # the dialogs at the end of the page instead (see `WebDialogRenderer`)
            [view for view in self._view.content_views if not isinstance(view, DialogView)],
            filled_view(self._view),
        )
        return Html(
            '<section {root_attributes} data-width="{lower}"{card} class="flex flex-col'
            ' gap-6">{content}</section>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            lower=self._view.web.width.name.lower(),
            # the main view's card reads it, as its column reads the width
            card=Markup("") if self._view.web.has_card else Markup(' data-card="none"'),
            content=content,
        )


class _WebLayoutRenderer(WebRenderer[TLayout]):
    def __init__(self, view: TLayout) -> None:
        super().__init__(view)
        if view.frame is not None:
            self._refresh_dispatcher["frame"] = self._mark_dirty

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    def _layout_html(self, content: Markup, classes: str, *, oob: bool) -> Markup:
        attributes = self._root_attributes(oob=oob)
        frame = self._view.frame
        if frame is None:
            return Html('<div {} class="{}">{}</div>').format(attributes, classes, content)
        legend = (
            Html(
                '<legend class="max-w-full wrap-anywhere px-1 text-sm font-semibold">{}</legend>'
            ).format(str(frame.title))
            if frame.title
            else Markup()
        )
        # an app's stylesheet selects a tone by its name, not by the classes, not in the API;
        # and a card by its own name: on the page's one surface, it is drawn as a frame
        tone = (
            Markup("")
            if frame.tone is None
            else Html(' data-cui-tone="{}"').format(frame.tone.name.lower())
        ) + (Markup(" data-cui-card") if frame.card else Markup(""))
        # The fieldset is the swap root; the inner div still measures its own width.
        return Html(
            '<fieldset {} data-cui-frame{} class="min-w-0 rounded-box border p-4 {}">'
            '{}<div class="{}">{}</div></fieldset>'
        ).format(attributes, tone, _tone_classes(frame.tone), legend, classes, content)


def _tone_classes(tone: Tone | None) -> str:
    """Get the classes of a frame's border and background, in full for Tailwind to find."""
    if tone is None:
        return "border-base-300"
    if tone is Tone.NEUTRAL:
        return "border-base-300 bg-base-200"
    if tone is Tone.INFO:
        return "border-info bg-info/10"
    if tone is Tone.SUCCESS:
        return "border-success bg-success/10"
    if tone is Tone.WARNING:
        return "border-warning bg-warning/10"
    if tone is Tone.ERROR:
        return "border-error bg-error/10"
    assert_never(tone)


# the classes in full, for Tailwind to find them in the source. At the start: a flex row's
# default, its cells as tall as the row, each view at its cell's top
_JUSTIFY = {Align.START: "", Align.CENTER: " justify-center", Align.END: " justify-end"}
_ITEMS = {Align.START: "", Align.CENTER: " items-center", Align.END: " items-end"}
_WIDE_JUSTIFY = {
    Align.START: "",
    Align.CENTER: " @2xl:justify-center",
    Align.END: " @2xl:justify-end",
}
_WIDE_ITEMS = {Align.START: "", Align.CENTER: " @2xl:items-center", Align.END: " @2xl:items-end"}


def _holds_only_fields(views: Iterable[View]) -> bool:
    """Tell whether a row or a grid of `views` shows form rows alone.

    They fit in narrower columns than a table or a chart: below 42rem, they go in as many
    columns as there is room for (see `.cui-field-row` in `app.css`), rather than in one.
    """
    return all(isinstance(view, FormRowView) for view in views if _is_shown(view))


#: a cell of a row whose views take shares of its width
_CELL: Final = Html(
    '<div class="cui-cell {}has-[>[hidden]]:hidden @2xl:flex-(--share)" style="--share: {}">'
    "{}</div>"
)
#: a cell of a view that fills a row that fills: as tall as the row, whatever its alignment,
#: and some height when the row has little, or stacks on a narrow screen: the page scrolls then
_FILLED_CELL: Final = Html(
    '<div data-fill class="min-h-64 self-stretch {}has-[>[hidden]]:hidden @2xl:flex-(--share)"'
    ' style="--share: {}">{}</div>'
)
#: the same, at least as tall as its `Fill` asks
_LEAST_FILLED_CELL: Final = Html(
    '<div data-fill data-fill-minimum class="self-stretch {}has-[>[hidden]]:hidden'
    ' @2xl:flex-(--share)" style="min-height: {}px; --share: {}">{}</div>'
)


class WebHorizontalRenderer(_WebLayoutRenderer[HorizontalView]):
    """Views side by side, each as wide as its share of the row.

    Each view sits in a cell carrying its share, an inline style rather than a class
    per share; the cell hides with its view, which swaps on its own. A row narrower than
    42rem stacks its views instead, as a column, unless none has a share (e.g. buttons):
    the share is a variable only the wide row's cells use. A cell without a share is as
    wide as its view, or narrower down to its view's minimum. When no view has a share,
    each keeps its own width, and those that don't fit the row go on the next line. A row
    of form rows alone goes on several lines instead of stacking (see `_holds_only_fields`).
    """

    _role = "horizontal"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        stretched_views = self._view.stretched_views
        # a view that can't fill raises here, even in a row that doesn't fill
        filled = {id(view): least_height for view, least_height in filled_views(self._view)}
        if not any(stretch > 0 for _, stretch in stretched_views):
            # as wide as their content, up to the row's width, where a label wraps: a
            # container query would measure them as 0 wide
            cells = Markup("").join(
                Html(
                    '<div class="cui-cell min-w-0 max-w-full has-[>[hidden]]:hidden"'
                    ' style="flex: none">'
                    "{}</div>"
                ).format(_view_html(view))
                for view, _ in stretched_views
                if _is_shown(view)
            )
            align = _JUSTIFY[self._view.align] + _ITEMS[self._view.vertical_align]
            return self._layout_html(cells, f"flex flex-wrap gap-6{align}", oob=oob)
        shared_cells: list[Markup] = []
        for view, stretch in stretched_views:
            if not _is_shown(view):
                continue
            # a view fills only in a row that fills: else the page would grow for it
            fills = self.fills and id(view) in filled
            if fills:
                assert isinstance(view.renderer, WebRenderer)  # a view that can fill
                view.renderer.fills = True
            width, share = (
                ("min-w-0 ", f"{stretch} 1 0%")
                if stretch > 0
                # no share: as wide as its content, narrower only down to its content's own
                # minimum: a row of buttons within wraps rather than overflows
                else ("", "0 1 auto")
            )
            least_height = filled[id(view)] if fills else None
            shared_cells.append(
                (_FILLED_CELL if fills else _CELL).format(width, share, _view_html(view))
                if least_height is None
                else _LEAST_FILLED_CELL.format(width, least_height, share, _view_html(view))
            )
        # stacked on a narrow screen, at the column's left as a page's views
        align = _WIDE_JUSTIFY[self._view.align] + _WIDE_ITEMS[self._view.vertical_align]
        holds_only_fields = _holds_only_fields(view for view, _ in stretched_views)
        content = Html('<div class="{}flex flex-col gap-6 @2xl:flex-row{}">{}</div>').format(
            "cui-field-row " if holds_only_fields else "", align, Markup("").join(shared_cells)
        )
        return self._layout_html(content, "@container", oob=oob)


class WebVerticalRenderer(_WebLayoutRenderer[VerticalView]):
    """Views one above the other, at the top of the column, like a page's."""

    _role = "vertical"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        # checked in any column, as on the other backends
        filled = filled_view(self._view)
        # a view fills only in a column that fills: else the page would grow for it
        content = _column_html(self._view.children_views, filled if self.fills else None)
        return self._layout_html(content, "flex flex-col gap-6", oob=oob)


class WebSplitterRenderer(WebRenderer[SplitterView]):
    """Panes side by side, each in a cell as wide as its share, a border between two.

    A border is an ARIA window splitter (a focusable separator) the user drags, or moves
    with the arrow keys. The browser shares the width between the panes beside it at
    once (see `page.js`), then posts every pane's width (`resize`). A key also posts those
    with the border as far as it goes (`furthest`), for a converter that rounds. Like every
    control, the splitter is never swapped back after one. A splitter narrower than 42rem stacks
    its panes, as a row does, without borders; side by side, a pane is at least 12rem
    wide, for its text to be read. A border shows only between panes shown (see
    `app.css`), as a pane hides and swaps on its own. Vertical, the panes share its
    height, 32rem, one above the other, each scrolling within its share.
    """

    _role = "splitter"

    def __init__(self, view: SplitterView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"sizes": self._mark_dirty, "border_text": self._mark_dirty}
        )

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.panes)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        is_vertical = view.orientation is Orientation.VERTICAL
        shown = sum(size for pane, size in zip(view.panes, view.sizes) if pane.is_visible) or 1
        disabled = "" if self.is_enabled else Markup(' aria-disabled="true"')
        # a separator's orientation is its line's: across the splitter
        border_orientation = "horizontal" if is_vertical else "vertical"
        pane_class = (
            "min-h-0 overflow-auto has-[>[hidden]]:hidden flex-(--share)"
            if is_vertical
            # side by side, each wide enough to read its text (`page.js` reads it too)
            else "min-w-0 has-[>[hidden]]:hidden @2xl:min-w-48 @2xl:flex-(--share)"
        )
        cells: list[str] = []
        before = 0  # the length of the panes shown before the border, in percent
        for index, (pane, size) in enumerate(zip(view.panes, view.sizes)):
            if not _is_shown(pane):
                continue
            pane_id = f"{self.widget_id}-pane-{index}"
            if index > 0:
                # its id gives it the focus back once the splitter is swapped
                cells.append(
                    Html(
                        '<div id="{pane_id}-border" class="cui-splitter-border" role="separator"'
                        ' aria-orientation="{border_orientation}" aria-controls="{pane_id}"'
                        ' aria-label="{border_text}" aria-valuemin="0"'
                        ' aria-valuemax="100" aria-valuenow="{round}"'
                        ' tabindex="{value}"{disabled}></div>'
                    ).format(
                        border_orientation=border_orientation,
                        pane_id=pane_id,
                        border_text=view.border_text,
                        round=round(100 * before / shown),
                        value=0 if self.is_enabled else -1,
                        disabled=disabled,
                    )
                )
            if pane.is_visible:
                before += size
            # in a splitter that fills, a view that can fill takes its pane's height
            fills = self.fills and may_fill(pane) and isinstance(pane.renderer, WebRenderer)
            if fills:
                assert isinstance(pane.renderer, WebRenderer)
                pane.renderer.fills = True
            cells.append(
                Html(
                    '<div id="{pane_id}" data-pane{fill} class="{pane_class}" style="--share:'
                    ' {size} 1 0%">{to_html}</div>'
                ).format(
                    pane_id=pane_id,
                    fill=Markup(" data-fill") if fills else Markup(""),
                    pane_class=pane_class,
                    size=size,
                    to_html=_view_html(pane),
                )
            )
        if is_vertical:
            return Html(
                '<div {} data-splitter><div class="flex h-128 flex-col">{}</div></div>'
            ).format(self._root_attributes(oob=oob), Markup("").join(cells))
        # the splitter's own width is queried from its root, the panes laid out inside it
        return Html(
            '<div {} class="@container" data-splitter>'
            '<div class="flex flex-col gap-6 @2xl:flex-row @2xl:gap-0">'
            "{}</div></div>"
        ).format(self._root_attributes(oob=oob), Markup("").join(cells))

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "resize":
            super().dispatch(event, form)
        lengths = self._read_lengths(form.get("lengths", ""))
        if lengths is None:
            return
        if "furthest" not in form:  # a drag
            take_lengths(self, self._view, lengths)
            return
        furthest = self._read_lengths(form["furthest"])
        if furthest is not None:
            take_lengths(self, self._view, lengths, lambda: furthest)

    def _read_lengths(self, text: str) -> list[float] | None:
        """Read the length of each pane that the page posts; None for a crafted text."""
        try:
            lengths = [float(length) for length in text.split(",")]
        except ValueError:
            return None
        if len(lengths) != len(self._view.panes) or not all(
            math.isfinite(length) and length >= 0 for length in lengths
        ):
            return None
        # the shares would be no numbers
        return lengths if math.isfinite(100 * sum(lengths)) else None


class WebExpanderRenderer(WebRenderer[ExpanderView]):
    """A `<details>` (daisyUI's collapse): its title, then the views one above the other.

    The browser opens and closes it on a click or a key on the title, then posts its
    `toggle`. Like every control, it is never swapped back after one, only when the
    server changes it. Its views swap on their own, shown or not. Disabled, its title
    can't be clicked or focused, as a disabled Qt button can't be pressed.
    """

    _role = "expander"

    def __init__(self, view: ExpanderView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {"title": self._mark_dirty, "is_expanded": self._mark_dirty}
        )

    @override
    def render(self) -> None:
        super().render()
        self._adopt(self._view.children_views)

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        is_open = " open" if self._view.is_expanded else ""
        summary_attributes = (
            "" if self.is_enabled else Markup(' tabindex="-1" aria-disabled="true"')
        )
        summary_classes = "" if self.is_enabled else " pointer-events-none opacity-50"
        content = Markup("").join(
            _view_html(view) for view in self._view.children_views if _is_shown(view)
        )
        # `toggle` also fires when the server swaps it in open: posting the state the
        # server already has, which `dispatch` ignores
        return Html(
            "<details {root_attributes}{is_open}"
            ' class="collapse collapse-arrow rounded-box border border-base-300 bg-base-100"'
            ' hx-post="/_composeui/widget/{widget_id}" hx-trigger="toggle"'
            ' data-post-event data-post-open hx-swap="none">'
            '<summary class="collapse-title font-semibold{summary_classes}"{summary_attributes}>'
            "{title}</summary>"
            '<div class="collapse-content flex flex-col gap-6">{content}</div></details>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            is_open=is_open,
            widget_id=self.widget_id,
            summary_classes=summary_classes,
            summary_attributes=summary_attributes,
            title=self._view.title,
            content=content,
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "toggle":
            super().dispatch(event, form)
        is_expanded = form.get("open") == "true"
        if is_expanded == self._view.is_expanded:
            return
        take_expanded(self, self._view, is_expanded=is_expanded)


class WebListRenderer(WebRenderer["ListView[Any]"]):
    """The records' views one above the other, each in an item of its own.

    As the records change, the response swaps only the items that changed: an item gone
    is deleted and a new one goes in after its neighbour. So the items kept, the one the
    user is busy in among them, are never swapped back. A change reordering the items
    kept, or anything else changing on the list, swaps the whole list instead. A record's
    view built since is rendered into the session; one gone is dropped from it.
    """

    _role = "list"

    def __init__(self, view: ListView[Any]) -> None:
        super().__init__(view)
        #: the records' views the page shows, as last sent, each with the number of its
        #: item's id; None until sent. It keeps them: a view gone from the list, whose item
        #: the next answer deletes, is still at its address, which no other view takes
        self._sent: list[tuple[View, str]] | None = None
        #: whether more than the records changed since, for which the whole list swaps
        self._is_whole = False
        self._refresh_dispatcher["item_views"] = self._refresh_item_views

    @override
    def render(self) -> None:
        super().render()
        self._render_items(self._view.item_views)

    def _render_items(self, views: list[View]) -> None:
        """Render the views built since the list was, into the session, and adopt them all.

        A view that the list dropped before, and that the app gave back, comes back with
        its ids.
        """
        built_since = [view for view in views if view.renderer is None]
        with self._in_session():
            for view in built_since:
                view.render(RendererType.WEB)
        self._remember(views)
        self._adopt(views)

    def _item_id(self, number: str) -> str:
        return f"{self.widget_id}-item-{number}"

    def _item_html(self, view: View, number: str) -> Markup:
        content = _view_html(view)
        return Html('<div id="{}">{}</div>').format(self._item_id(number), content)

    def _numbered(self, views: list[View]) -> list[tuple[View, str]]:
        """Get `views` with the numbers of their items' ids: those sent keep theirs."""
        numbers = {} if self._sent is None else {id(view): number for view, number in self._sent}
        target = self._target
        return [
            (
                view,
                numbers.get(id(view))
                or (process_number() if target is None else target.next_number()),
            )
            for view in views
        ]

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        items = self._numbered(self._view.item_views)
        sent, self._sent = self._sent, items
        is_whole, self._is_whole = self._is_whole, False
        if oob and not is_whole and sent is not None:
            shown = {id(view) for view, _number in items}
            was_sent = {id(view) for view, _number in sent}
            kept = [id(view) for view, _number in sent if id(view) in shown]
            if kept == [id(view) for view, _number in items if id(view) in was_sent]:
                return self._changes_html(sent, items, shown, was_sent)
        html = Markup("").join(self._item_html(view, number) for view, number in items)
        # `cui-list`: its expanders join in one box (see `css/app.css`)
        return Html('<div {} class="cui-list flex flex-col gap-3">{}</div>').format(
            self._root_attributes(oob=oob), html
        )

    def _changes_html(
        self,
        sent: list[tuple[View, str]],
        items: list[tuple[View, str]],
        shown: set[int],
        was_sent: set[int],
    ) -> Markup:
        """Delete the items gone and put the new ones after their neighbour, in order.

        Those side by side go together, after an item that the page has: htmx looks for the
        places of an answer's fragments before it adds any of them.
        """
        fragments = [
            Html('<div id="{}" hx-swap-oob="delete"></div>').format(self._item_id(number))
            for view, number in sent
            if id(view) not in shown
        ]
        place = f"afterbegin:#{self.widget_id}"
        for is_new, run in itertools.groupby(items, key=lambda item: id(item[0]) not in was_sent):
            together = list(run)
            if is_new:
                added = Markup("").join(self._item_html(view, number) for view, number in together)
                fragments.append(Html('<div hx-swap-oob="{}">{}</div>').format(place, added))
            else:
                place = f"afterend:#{self._item_id(together[-1][1])}"
        return Markup("").join(fragments)

    def _refresh_item_views(
        self, view: ListView[Any], _rendered_object: str, value: list[View]
    ) -> None:
        self._render_items(value)
        # still the views before: the change lands in the view after its renderers hear it
        kept = {id(item_view) for item_view in value}
        gone = [item_view for item_view in view.item_views if id(item_view) not in kept]
        self._forget(gone)
        dirty = _DIRTY.get()
        if dirty is not None:
            dirty[self.widget_id] = self

    @override
    def _mark_dirty(self, view: ListView[Any], rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)


class WebTabPageRenderer(_BuiltWhenShown[TabPage]):
    """A tab's views in a column, which its tabs put in a panel under its tab.

    Its title, badge, visibility and enabled state are its tab's too. A change of the title
    or the badge swaps the tab's label alone, a badge being a count that may change often;
    of the visibility or the enabled state, its tabs. Only the current tab's views are sent:
    another tab's column is empty until picked.
    """

    _role = "tab_page"

    def __init__(self, view: TabPage) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "title": self._refresh_label,
                "badge": self._refresh_label,
                "is_visible": self._refresh_tab,
                "is_enabled": self._refresh_tab,
            }
        )

    @override
    def _content_views(self) -> list[View]:
        return self._view.children_views

    @property
    def is_current(self) -> bool:
        """Whether this is the page of the tab shown, whose views are sent."""
        return not isinstance(self.parent, WebTabsRenderer) or self.parent.is_current(self)

    @override
    def shows(self, _child: WebRenderer[Any]) -> bool:
        return self.is_current

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        # checked in any tabs, as on the other backends
        filled = filled_view(self._view)
        # a tab's view fills only in tabs that fill: else the page would grow for it
        content = (
            _column_html(self._view.children_views, filled if self.fills else None)
            if self.is_current
            else Markup()
        )
        return Html('<div {} class="flex flex-col gap-6">{}</div>').format(
            self._root_attributes(oob=oob), content
        )

    def _refresh_tab(self, view: TabPage, rendered_object: str, value: Any) -> None:
        self._refresh_enabled(view, rendered_object, value)
        self._tabs.swap_whole()

    def _refresh_label(self, _view: TabPage, _rendered_object: str, _value: str) -> None:
        self._tabs.swap_label(self)

    @property
    def _tabs(self) -> WebTabsRenderer:
        """Get the tabs that hold this page: a tab page is a tab of a `TabView`."""
        assert isinstance(self.parent, WebTabsRenderer)
        return self.parent


def _tab_badge(badge: str) -> Markup:
    """Get a tab's badge after its title; the space keeps the two words apart in its name."""
    if badge == "":
        return Markup()
    return Html(' <span class="badge badge-sm badge-neutral">{}</span>').format(badge)


class WebTabsRenderer(WebRenderer[TabView]):
    """A row of tabs (an ARIA tab list), then a panel per tab, only the current one shown.

    Only the current tab's page is sent, the others' left empty: an app's many tabs
    don't weigh on each response, nor the browser's page. The browser shows the tab
    picked, by a click or the arrow keys (see `page.js`), before posting it (`select`):
    its answer fills the panel picked and empties the one left. Like every control, the
    tabs are never swapped back after a pick, only when the server changes them.
    """

    _role = "tabs"
    #: read by `TabView`: it renders only the tabs, and this renderer their views, once shown
    renders_on_demand = True
    _part_marks = ("_labels", "_is_whole")

    def __init__(self, view: TabView) -> None:
        super().__init__(view)
        #: whether more than the tabs' labels changed since sent, for which the tabs swap whole
        self._is_whole = False
        #: the tab pages whose label changed since sent: their labels alone swap
        self._labels: set[WebTabPageRenderer] = set()
        self._refresh_dispatcher["current_index"] = self._refresh_current_index

    @override
    def render(self) -> None:
        super().render()
        for tab in self._view.tabs:
            assert isinstance(tab.renderer, WebTabPageRenderer)  # a tab page's, which the web has
            tab.renderer.defer()
        self._build(self._view.current_index)
        self._adopt(self._view.tabs)

    def _build(self, index: int) -> None:
        """Build the views of the tab at `index`, as it shows: none in a tab view without tabs."""
        for tab in self._view.tabs[index : index + 1]:
            assert isinstance(tab.renderer, WebTabPageRenderer)
            tab.renderer.build()

    def _refresh_current_index(self, view: TabView, rendered_object: str, value: int) -> None:
        self._build(value)  # the view holds it once this returns
        self._mark_dirty(view, rendered_object, value)

    @override
    def _mark_dirty(self, view: TabView, rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)

    def swap_whole(self) -> None:
        """Swap the tabs whole, with their panels: a tab's visibility or state changed."""
        self._mark_dirty(self._view, self.widget_id, None)

    def swap_label(self, page: WebTabPageRenderer) -> None:
        """Swap the label of `page`'s tab alone, never the tab's own selected state.

        The browser shows a tab picked before its post arrives (`page.js`): an answer that
        left before it would show the tab left again, if it swapped the whole tab.
        """
        self._labels.add(page)
        dirty = _DIRTY.get()
        if dirty is not None:
            dirty[self.widget_id] = self

    def _label_html(self, index: int, tab: TabPage, *, oob: bool) -> Markup:
        """Get the label of the tab at `index`: its title, then its badge."""
        return Html('<span id="{}-tab-{}-label"{}>{}{}</span>').format(
            self.widget_id,
            index,
            Markup(' hx-swap-oob="true"') if oob else Markup(),
            tab.title,
            _tab_badge(tab.badge),
        )

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        is_whole, self._is_whole = self._is_whole, False
        labels, self._labels = self._labels, set()
        if oob and not is_whole:
            return Markup("").join(
                self._label_html(index, tab, oob=True)
                for index, tab in enumerate(self._view.tabs)
                if tab.renderer in labels
            )
        current = self._view.current_index
        tabs: list[str] = []
        panels: list[str] = []
        for index, tab in enumerate(self._view.tabs):
            assert isinstance(tab.renderer, WebRenderer)  # a tab page's, which the web has
            tab.renderer.fills = self.fills
            tab_id, panel_id = f"{self.widget_id}-tab-{index}", f"{self.widget_id}-panel-{index}"
            is_current = index == current
            active = " tab-active" if is_current else ""
            hidden = "" if tab.is_visible else " hidden"
            disabled = "" if tab.is_enabled and self.is_enabled else " disabled"
            # only the current tab in the tab order: the arrow keys move between them
            tabs.append(
                Html(
                    '<button type="button" role="tab" id="{tab_id}" aria-controls="{panel_id}"'
                    ' aria-selected="{lower}" tabindex="{value}"'
                    ' class="tab{active}" data-tab hx-post="/_composeui/widget/{widget_id}"'
                    """ hx-vals='{{"event": "select", "index": "{index}"}}' hx-swap='none'"""
                    "{hidden}{disabled}>{label}"
                    '<span class="cui-tab-line" aria-hidden="true"></span></button>'
                ).format(
                    tab_id=tab_id,
                    panel_id=panel_id,
                    lower=str(is_current).lower(),
                    value=0 if is_current else -1,
                    active=active,
                    widget_id=self.widget_id,
                    index=index,
                    hidden=hidden,
                    disabled=disabled,
                    label=self._label_html(index, tab, oob=False),
                )
            )
            panels.append(
                Html(
                    '<div role="tabpanel" id="{panel_id}"'
                    ' aria-labelledby="{tab_id}"{value}>{to_html}</div>'
                ).format(
                    panel_id=panel_id,
                    tab_id=tab_id,
                    value="" if is_current else " hidden",
                    to_html=tab.renderer.to_html(),
                )
            )
        return Html(
            '<div {root_attributes} class="flex flex-col gap-4">'
            '<div role="tablist" class="tabs tabs-border">{join}</div>'
            "{join2}</div>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            join=Markup("").join(tabs),
            join2=Markup("").join(panels),
        )

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event != "select":
            super().dispatch(event, form)
        try:
            index = int(form.get("index", ""))
        except ValueError:
            return
        if not 0 <= index < len(self._view.tabs) or index == self._view.current_index:
            return
        if not self._view.tabs[index].is_enabled:
            raise UnsupportedEventError(self, event)
        left = self._view.tabs[self._view.current_index]
        self._build(index)  # first, so that the view's callbacks can use its views
        dirty = _DIRTY.get()
        assert dirty is not None  # a browser event's, collected by `handle_event`
        for tab in (left, self._view.tabs[index]):
            assert isinstance(tab.renderer, WebRenderer)  # a tab page's, which the web has
            dirty[tab.renderer.widget_id] = tab.renderer
        take_tab(self, self._view, index)

    def is_current(self, page: WebRenderer[Any]) -> bool:
        """Whether `page` is the renderer of the current tab's page."""
        current = self._view.current_tab
        return current is not None and current.renderer is page


class WebGridRenderer(_WebLayoutRenderer[GridView]):
    """Views in a grid's cells: equally wide columns, rows as tall as their views.

    The columns and each view's cell are variables rather than a class per count; a cell
    placed rather than flowed stays where it is when an earlier one hides. A grid
    narrower than 42rem stacks its views instead, in one column, row by row: only the
    wide grid uses the variables. A grid of form rows alone keeps several columns there
    (see `_holds_only_fields`).
    """

    _role = "grid"

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        column_count = self._view.column_count
        holds_only_fields = _holds_only_fields(view for view, _ in self._view.positioned_views)
        cells = Markup("").join(
            Html(
                '<div class="cui-cell {field}{whole_line}min-w-0 has-[>[hidden]]:hidden'
                ' @2xl:[grid-area:var(--area)]"'
                ' style="--area: {value} / {value2} / span {row_span} / span {column_span}">'
                "{to_html}</div>"
            ).format(
                field="cui-field-cell " if holds_only_fields else "",
                whole_line="cui-whole-line " if column_span == column_count else "",
                value=row + 1,
                value2=column + 1,
                row_span=row_span,
                column_span=column_span,
                to_html=_view_html(view),
            )
            for view, (row, column, row_span, column_span) in self._view.positioned_views
            if _is_shown(view)
        )
        columns = f"repeat({column_count}, minmax(0, 1fr))"
        content = Html(
            '<div class="{fields}grid grid-cols-1 items-start gap-6 @2xl:grid-cols-(--columns)"'
            ' data-columns="{column_count}"'
            ' style="--columns: {columns}; --column-count: {column_count}">{cells}</div>'
        ).format(
            fields="cui-field-grid " if holds_only_fields else "",
            columns=columns,
            column_count=column_count,
            cells=cells,
        )
        return self._layout_html(content, "@container", oob=oob)
