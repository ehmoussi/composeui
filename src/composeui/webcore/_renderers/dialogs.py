"""The web renderers of dialogs: a message or question, and a form in a dialog."""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING, Any, Optional, Union

from markupsafe import Markup
from typing_extensions import assert_never, override

from composeui.core.view import (
    BlankDialogView,
    DialogKind,
    DialogView,
    OkCancelDialogView,
    PageWidth,
)
from composeui.webcore.markup import Html

if TYPE_CHECKING:
    from collections.abc import Mapping

    from composeui.core.backend import HoldingDialogView

from composeui.webcore.changes import _DIRTY
from composeui.webcore.webrenderer import _WHOLE, WebRenderer, _view_html


class _Swap(enum.Enum):
    """How the next response swaps a dialog, drawn at the end of the page."""

    #: in place: the page holds it
    REPLACE = enum.auto()
    #: added at the page's end: built since the page was sent, e.g. a new record's
    ADD = enum.auto()
    #: removed: its record is gone
    DELETE = enum.auto()


def _box_width(width: Union[PageWidth, int]) -> str:
    """Get the classes of a dialog's box as wide as `width` lets it grow, within the window."""
    if not isinstance(width, PageWidth):
        return ""  # a style's (`_box_style`)
    if width is PageWidth.NARROW:
        return ""  # daisyUI's own, 32rem
    if width is PageWidth.WIDE:
        return " max-w-4xl"
    if width is PageWidth.FULL:
        return " max-w-none"
    assert_never(width)


def _box_style(width: Union[PageWidth, int], max_height: Optional[int]) -> Markup:
    """Get the style of a dialog's box as large as these pixels let it grow, within the window.

    And at least a few lines high, between its title and its buttons.
    """
    rules = []
    if not isinstance(width, PageWidth):
        rules.append(f"max-width: {int(width)}px")
    if max_height is not None:
        rules.append(f"max-height: clamp(14rem, {int(max_height)}px, 100vh)")
    return Html(' style="{}"').format("; ".join(rules)) if rules else Markup("")


class WebDialogRenderer(WebRenderer[DialogView]):
    """A modal `<dialog>`, opened by the page's script once swapped in shown.

    The main renderer puts every dialog at the end of the page, outside any page's
    slot, which hides its content. A button closes the dialog in the browser, so focus
    goes back where it was, then posts its answer; Escape posts a dismissal. The
    server then swaps the dialog closed: it isn't the button's own fragment, and is
    closed already.
    """

    #: its `dispatch` decides by event: a second click on a dialog just closed does nothing
    @property
    @override
    def takes_events(self) -> bool:
        return self._is_held

    @property
    @override
    def is_enabled(self) -> bool:
        return self._view.is_enabled and (self.parent is None or self.parent.child_is_enabled(self))

    _role = "dialog"
    is_drawn_apart = True

    def __init__(self, view: DialogView) -> None:
        super().__init__(view)
        #: how the next response swaps it
        self._swap = _Swap.REPLACE
        self._refresh_dispatcher.update(
            dict.fromkeys(
                ("title", "text", "kind", "accept_text", "reject_text", "is_destructive"),
                self._mark_dirty,
            )
        )

    @override
    def render(self) -> None:
        is_new = self._rendered_object is None
        super().render()
        dirty = _DIRTY.get()
        if is_new and dirty is not None:
            # built during a request, e.g. a new record's: the page sent has no place for it
            self._swap = _Swap.ADD
            dirty[self.widget_id] = self

    @property
    @override
    def is_in_page(self) -> bool:
        # its record gone: the page holds it until its delete goes out
        return self._swap is _Swap.DELETE or super().is_in_page

    @override
    def came_back(self) -> None:
        dirty = _DIRTY.get()
        if dirty is None:
            return  # the page, sent whole next, has it
        # drawn apart, the record's answer doesn't bring it: back at the page's end, unless
        # its delete hasn't gone out yet
        self._swap = _Swap.REPLACE if self._swap is _Swap.DELETE else _Swap.ADD
        dirty[self.widget_id] = self

    @override
    def left_page(self) -> None:
        # drawn apart, its record's fragment doesn't hold it
        dirty = _DIRTY.get()
        if dirty is None:
            return  # the page, sent whole next, leaves it out
        if self._swap is _Swap.ADD:  # never sent
            self._swap = _Swap.REPLACE
            dirty.pop(self.widget_id, None)
        else:
            self._swap = _Swap.DELETE
            dirty[self.widget_id] = self

    @override
    def show_again(self, parts: Mapping[str, Any] = _WHOLE) -> None:
        # the lost answer may have added it, or removed it before it came back: the page
        # replaces it, or adds it if it lacks it (`page.js`)
        if self._swap is _Swap.ADD:
            self._swap = _Swap.REPLACE
        super().show_again(parts)

    @override
    def page_sent(self) -> None:
        # a page without it, if it was to delete: back later, it is added
        self._swap = _Swap.REPLACE

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        # only the open one: the page draws every closed one too
        if self._view.is_visible:
            self.follow_view()
        swap, self._swap = self._swap, _Swap.REPLACE
        if not oob:  # e.g. with the whole page
            return self._dialog_html(oob=False)
        if swap is _Swap.REPLACE:
            return self._dialog_html(oob=True)
        if swap is _Swap.ADD:
            # at the end of the page, with the dialogs drawn with it
            return Html('<div hx-swap-oob="beforeend:#app">{}</div>').format(
                self._dialog_html(oob=False)
            )
        if swap is _Swap.DELETE:
            return Html('<div id="{}" hx-swap-oob="delete"></div>').format(self.widget_id)
        assert_never(swap)

    def _dialog_html(self, *, oob: bool) -> Markup:
        """Get the dialog's HTML; with `oob`, swapped in place."""
        view = self._view
        title_id = f"{self.widget_id}-title"
        text_id = f"{self.widget_id}-text"
        disabled = "" if self.is_enabled else " disabled"
        is_confirm = view.kind is DialogKind.CONFIRM
        # a destructive confirmation focuses its rejecting button: Enter mustn't lose anything
        is_safe_first = is_confirm and view.is_destructive
        reject = (
            self._button_html("reject", view.reject_text, "btn", disabled, is_focused=is_safe_first)
            if is_confirm
            else ""
        )
        accept = self._button_html(
            "accept",
            view.accept_text,
            "btn btn-error" if is_safe_first else "btn btn-primary",
            disabled,
            is_focused=not is_safe_first,
        )
        # a disabled dialog can't be closed: its answer would be ignored. Not the `cancel` of a
        # file field in it, whose chooser the user closes
        cancel = (
            Html(
                ' hx-post="/_composeui/widget/{}" hx-trigger="cancel from:self"'
                """ hx-vals='{{"event": "dismiss"}}'"""
            ).format(self.widget_id)
            if self.is_enabled
            else " data-keep-open"
        )
        title = (
            Html('<h2 id="{}" class="text-lg font-bold">{}</h2>').format(title_id, view.title)
            if view.title
            else ""
        )
        labelledby = Html(' aria-labelledby="{}"').format(title_id) if view.title else ""
        return Html(
            '<dialog {root_attributes} class="modal" data-dialog'
            '{labelledby} aria-describedby="{text_id}"{cancel}{guard} hx-swap="none">'
            '<div class="modal-box">{title}'
            '<p id="{text_id}" class="py-4 whitespace-pre-line">{text}</p>'
            '<div class="modal-action">{reject}{accept}</div></div></dialog>'
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            labelledby=labelledby,
            text_id=text_id,
            cancel=cancel,
            guard=(
                Markup(" data-guards-study")
                if view._guards_study  # noqa: SLF001 (its own choice, for renderers)
                else ""
            ),
            title=title,
            text=view.text,
            reject=reject,
            accept=accept,
        )

    def _button_html(
        self, event: str, text: str, classes: str, disabled: str, *, is_focused: bool
    ) -> Markup:
        # the dialog's own `close`, not `cancel`: no dismissal posted on top of the answer
        autofocus = " autofocus" if is_focused else ""
        return Html(
            '<button type="button" class="{classes}" hx-post="/_composeui/widget/{widget_id}"'
            """ hx-vals='{{"event": "{event}"}}'"""
            ' hx-swap="none" data-close-dialog{autofocus}{disabled}>'
            "{text}</button>"
        ).format(
            classes=classes,
            widget_id=self.widget_id,
            event=event,
            autofocus=autofocus,
            disabled=disabled,
            text=text,
        )

    @property
    def _answers(self) -> tuple[str, ...]:
        """The answers that the page can send: a post of another one is refused."""
        return ("accept", "reject", "dismiss")

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        answers = {
            "accept": self._view.accept,
            "reject": self._view.reject,
            "dismiss": self._view.dismiss,
        }
        answer = answers.get(event) if event in self._answers else None
        if answer is None:
            super().dispatch(event, form)  # raises: no answer of a dialog's
        elif self.is_enabled:
            answer()


class WebBlankDialogRenderer(WebDialogRenderer):
    """A modal `<dialog>` holding a view above the buttons it declares.

    Neither its buttons nor Escape close it in the browser: its view decides, and the server
    then swaps it closed.
    """

    _role = "blank_dialog"

    def __init__(self, view: HoldingDialogView) -> None:
        super().__init__(view)
        self._holding_view = view
        self._refresh_dispatcher.update(
            {
                "max_height": self._mark_dirty,
                "web": self._mark_dirty,
                # the other backends' only
                "qt": self._noop,
                "textual": self._noop,
                # each button follows it (`is_blocked`), and swaps by itself
                "has_failing_check": self._noop,
            }
        )
        if isinstance(view, BlankDialogView):
            self._refresh_dispatcher["can_dismiss"] = self._noop  # its view decides, at each Escape

    @property
    @override
    def _answers(self) -> tuple[str, ...]:
        return ("dismiss",)  # its buttons have posts of their own

    @override
    def render(self) -> None:
        super().render()
        view = self._holding_view
        self._adopt([view.content, view.log_view, *view.buttons])

    @property
    def _keeps_open(self) -> bool:
        """Whether Escape leaves the dialog open in the browser, until the answer."""
        return True

    @staticmethod
    def _noop(_view: DialogView, _rendered_object: str, _value: object) -> None:
        pass

    @override
    def _dialog_html(self, *, oob: bool) -> Markup:
        view = self._holding_view
        title_id = f"{self.widget_id}-title"
        text_id = f"{self.widget_id}-text"
        cancel = (
            Html(
                ' hx-post="/_composeui/widget/{}" hx-trigger="cancel from:self"'
                """ hx-vals='{{"event": "dismiss"}}'{}"""
            ).format(self.widget_id, Markup(" data-keep-open") if self._keeps_open else "")
            if self.is_enabled
            else " data-keep-open"
        )
        title = (
            Html('<h2 id="{}" class="cui-dialog-head text-lg font-bold">{}</h2>').format(
                title_id, view.title
            )
            if view.title
            else ""
        )
        text = (
            Html('<p id="{}" class="whitespace-pre-line">{}</p>').format(text_id, view.text)
            if view.text
            else ""
        )
        labelledby = Html(' aria-labelledby="{}"').format(title_id) if view.title else ""
        describedby = Html(' aria-describedby="{}"').format(text_id) if view.text else ""
        form_html = _view_html(view.content)
        log_html = _view_html(view.log_view)
        actions = self._actions_html(Markup("").join(_view_html(button) for button in view.buttons))
        return Html(
            '<dialog {root_attributes} class="modal" data-dialog'
            '{labelledby}{describedby}{cancel} hx-swap="none">'
            '<div class="modal-box flex flex-col gap-4{box_width}"{box_style}{box_attributes}>'
            '{title}{text}{form_html}<div class="cui-dialog-foot">{log_html}{actions}</div>'
            "</div></dialog>"
        ).format(
            root_attributes=self._root_attributes(oob=oob),
            box_width=_box_width(view.web.width),
            box_style=_box_style(view.web.width, view.max_height),
            # its box takes the focus, not a button: the user may be typing
            box_attributes=(
                Markup(' tabindex="-1" autofocus')
                if view._opens_by_itself  # noqa: SLF001 (its own choice, for renderers)
                else ""
            ),
            labelledby=labelledby,
            describedby=describedby,
            cancel=cancel,
            title=title,
            text=text,
            form_html=form_html,
            log_html=log_html,
            actions=actions,
        )

    def _actions_html(self, buttons: Markup) -> Markup:
        """Get the row of the buttons, `buttons` its own: none without any."""
        return Html('<div class="modal-action">{}</div>').format(buttons) if buttons else buttons


class WebFormDialogRenderer(WebBlankDialogRenderer):
    """A modal `<dialog>` holding its form or other view, then Cancel and OK.

    OK is disabled while the view says so, e.g. while a check of the form fails, and only
    it swaps when that changes.
    The dialog itself, swapped while open, would take back what the user is typing.
    Unlike a message's, OK doesn't close the dialog in the browser: the form may refuse
    it, the dialog then staying open with its checks shown. The server swaps it closed
    once accepted. Cancel and Escape close it first, as for any dialog. A content dialog
    of kind message has OK alone, and its Escape accepts: as OK, it stays open in the
    browser until the server swaps it closed.
    """

    _role = "form_dialog"
    _part_marks = ("_is_whole",)

    def __init__(self, view: OkCancelDialogView) -> None:
        super().__init__(view)
        self._form_view = view
        #: whether more than OK changed since the dialog was last sent: then it swaps whole
        self._is_whole = False
        self._refresh_dispatcher["is_accept_enabled"] = self._refresh_accept
        self._refresh_dispatcher["has_failing_check"] = self._refresh_accept

    @override
    def changed_parts(self) -> Mapping[str, Any]:
        # one that the answer adds to the page goes whole, whatever changed in it
        return {"_is_whole": self._is_whole or self._swap is not _Swap.REPLACE}

    @property
    def accept_id(self) -> str:
        return f"{self.widget_id}-accept"

    @property
    @override
    def _answers(self) -> tuple[str, ...]:
        if self._form_view.kind is DialogKind.CONFIRM:
            return ("accept", "reject", "dismiss")
        return ("accept", "dismiss")  # OK alone

    @property
    @override
    def _keeps_open(self) -> bool:
        # a message's Escape accepts, which its checks may refuse
        return self._form_view.kind is not DialogKind.CONFIRM

    @override
    def _dialog_html(self, *, oob: bool) -> Markup:
        is_whole, self._is_whole = self._is_whole, False
        if oob and not is_whole:
            return self._accept_html(oob=True)
        return super()._dialog_html(oob=oob)

    @override
    def _actions_html(self, buttons: Markup) -> Markup:
        view = self._form_view
        disabled = "" if self.is_enabled else " disabled"
        reject = (
            self._button_html("reject", view.reject_text, "btn", disabled, is_focused=False)
            if view.kind is DialogKind.CONFIRM
            else ""
        )
        return Html('<div class="modal-action">{}{}{}</div>').format(
            reject, buttons, self._accept_html(oob=False)
        )

    def _accept_html(self, *, oob: bool) -> Markup:
        swap = Markup(' hx-swap-oob="true"') if oob else ""
        disabled = "" if self.is_enabled and self._form_view.can_accept else " disabled"
        return Html(
            '<button id="{accept_id}" type="button" class="btn btn-primary"{swap}'
            ' hx-post="/_composeui/widget/{widget_id}"'
            """ hx-vals='{{"event": "accept"}}' hx-swap="none"{disabled}>"""
            "{accept_text}</button>"
        ).format(
            accept_id=self.accept_id,
            swap=swap,
            widget_id=self.widget_id,
            disabled=disabled,
            accept_text=self._form_view.accept_text,
        )

    def _refresh_accept(self, view: DialogView, rendered_object: str, value: Any) -> None:
        super()._mark_dirty(view, rendered_object, value)

    @override
    def _mark_dirty(self, view: DialogView, rendered_object: str, value: Any) -> None:
        self._is_whole = True
        super()._mark_dirty(view, rendered_object, value)
