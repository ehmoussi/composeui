"""The Qt renderer base and its shared main-thread invoker."""

from __future__ import annotations

import functools
import weakref
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar, cast

from qtpy.QtCore import QObject, Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QDialog, QMainWindow, QSizePolicy, QWidget
from typing_extensions import TypeVarTuple, Unpack, override

from composeui.core._views.base import _RefusingInput
from composeui.core.renderer import USE_FIELDS, NoRenderedObjectError, Renderer, ViewLike
from composeui.core.view import EnlargeMixin, FormRowView
from composeui.qtcore.qtslot import connect_slot, ending_edits
from composeui.qtcore.theme import set_theme_style, theme_color, theme_text_color
from composeui.qtcore.widgets.qenlarger import VIEW_HIDDEN, QEnlarger
from composeui.qtcore.widgets.qleastheight import QLeastHeight
from composeui.qtcore.widgets.qplaintext import plain_tool_tip

if TYPE_CHECKING:
    from collections.abc import Callable

    from qtpy.QtCore import SignalInstance
    from qtpy.QtGui import QAction

    from composeui.core.signal import Signal


__all__ = ["QtWidgetRenderer"]

TView = TypeVar("TView", bound=ViewLike)
TWidget = TypeVar("TWidget", bound="QWidget | QAction")
_Ts = TypeVarTuple("_Ts")


class _MainThreadInvoker(QObject):
    """Bridges a call from any thread onto the thread that owns this `QObject`."""

    _invoke = QtSignal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self._invoke.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def call(self, owner: object, callback: Callable[[], None]) -> None:
        """Call `callback` on this object's thread, unless `owner` is collected by then."""
        self._invoke.emit(weakref.ref(owner), callback)

    @staticmethod
    def _run(owner: weakref.ref[object], callback: Callable[[], None]) -> None:
        # as when each renderer had an invoker of its own, deleted with it
        if owner() is not None:
            callback()


@functools.cache
def _main_thread_invoker() -> _MainThreadInvoker:
    """Get the invoker of the renderers, made on the main thread with the first of them.

    One for all: PySide searches all the connections to Python callables of the process each
    time a sender of one is deleted. The invoker is such a sender, so an invoker per renderer
    made freeing a page take a time that grew with the square of its size.
    """
    return _MainThreadInvoker()


class QtWidgetRenderer(Renderer[TView, TWidget]):
    #: a field renderer's style sheet while its form row is invalid (see
    #: `FormRowView.is_invalid`), with ``{error}`` for the accent or ``{text}`` for readable text.
    #: None for a widget that is never a row's field.
    _invalid_style: ClassVar[str | None] = None
    #: whether it draws a part of a form row other than its field, such as its label: the
    #: row's `tooltip` is its field's
    _is_row_part: ClassVar[bool] = False
    #: whether it's showing a value that code set: what its widgets report then isn't the user's
    shows_code: bool = False
    #: whether the widget has shown the view's values, once at least (`refresh`)
    _is_shown = False

    def __init__(self, view: TView) -> None:
        super().__init__(view)
        self._refresh_dispatcher.update(
            {
                "is_visible": self._refresh_visible,
                "is_enabled": self._refresh_enabled,
            }
        )
        if not (self._is_row_part and isinstance(view, FormRowView)):
            self._refresh_dispatcher["tooltip"] = self._refresh_tooltip
        if self._invalid_style is not None and isinstance(view, FormRowView):
            # only a row has these: the same renderer also draws a standalone field
            self._refresh_dispatcher.update(
                {
                    name: self._invalid_refresher(name)
                    for name in ("log_message", "log_type", "has_form_error")
                }
            )
        elif self._invalid_style is not None and isinstance(cast("object", view), _RefusingInput):
            # outside a form, a field has no message: it only shows as invalid
            self._refresh_dispatcher["_refused_text"] = self._refresh_refused_text
        self._main_thread_invoker = _main_thread_invoker()  # made here, on the main thread
        #: whether the view takes the spare height of its column (`FILL`): set by `fill`
        self.fills = False
        #: the button enlarging the view (`EnlargeMixin`), once `can_enlarge` asks for it
        self._enlarger: QEnlarger | None = None
        # a mixin of views that mypy can't see a view of the type variable take
        if isinstance(cast("object", view), EnlargeMixin):
            self._refresh_dispatcher.update(
                {
                    "can_enlarge": self._refresh_can_enlarge,
                    "enlarge_text": self._refresh_enlarge_text,
                    "restore_text": self._refresh_restore_text,
                }
            )

    def fill(self, minimum_height: int | None = None) -> None:
        """Take the spare height of the column holding the view (`FILL`), whatever its height.

        The widget keeps at least `minimum_height` pixels, None for its own least height.
        A renderer whose view has a height of its own overrides it to give that up too.
        """
        self.fills = True
        widget = self._rendered_object
        assert isinstance(widget, QWidget)  # a column fills a view it added
        policy = widget.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        widget.setSizePolicy(policy)
        if minimum_height is not None:
            QLeastHeight(widget, minimum_height)  # the widget holds it

    @override
    def call_on_main_thread(self, callback: Callable[[], None]) -> None:
        self._main_thread_invoker.call(self, callback)

    def _connect(self, signal: SignalInstance, *methods: Callable[..., object]) -> None:
        """Call `methods`, in order, on each emit of `signal`, a signal of this renderer's widget.

        All the methods of a signal in one call: a slot each would take longer to make. They don't
        hear a widget inside this renderer's report a value that code sets: `refresh` and
        `refresh_attribute` block the signals of the widget itself only.
        """
        assert self._rendered_object is not None  # it holds the slot
        connect_slot(signal, self._rendered_object, *methods, renderer=self)

    def _relay(self, signal: Signal[Unpack[_Ts]], qt_signal: SignalInstance) -> None:
        """Call the callbacks of the view's `signal` on each emit of the widget's `qt_signal`."""
        self._connect(qt_signal, signal.call_callbacks)

    @override
    def render_view(self) -> None:
        self.render()
        # a `render` of an app that doesn't call `refresh`: the widget would show its own default
        if not self._is_shown and self._rendered_object is not None:
            self.refresh()

    @property
    def qt_object(self) -> TWidget | None:
        return self._rendered_object

    @override
    def refresh(self) -> None:
        if self._rendered_object is None:
            raise NoRenderedObjectError
        self._is_shown = True
        was_showing, self.shows_code = self.shows_code, True
        was_blocked = self._rendered_object.blockSignals(True)  # noqa: FBT003 (Qt's API)
        try:
            super().refresh()
        finally:
            self._rendered_object.blockSignals(was_blocked)
            self.shows_code = was_showing

    @override
    def refresh_attribute(self, attr_name: str, value: Any) -> None:
        """Show `value`, the new value of `attr_name`, without the widget emitting signals.

        Not for `is_visible` and `is_enabled` of the widget that the user is in: a field that they
        must leave reports the end of the edit.
        """
        if self._rendered_object is None:
            raise NoRenderedObjectError
        shown: object = self._rendered_object
        if attr_name in USE_FIELDS and isinstance(shown, QWidget) and shown.hasFocus():
            with ending_edits():
                super().refresh_attribute(attr_name, value)
            return
        # a widget inside this one that the user is in reports the end of its edit too
        was_showing, self.shows_code = self.shows_code, attr_name not in USE_FIELDS
        was_blocked = self._rendered_object.blockSignals(True)  # noqa: FBT003 (Qt's API)
        try:
            super().refresh_attribute(attr_name, value)
        finally:
            self._rendered_object.blockSignals(was_blocked)
            self.shows_code = was_showing

    @staticmethod
    def _refresh_visible(_view: TView, renderer_object: TWidget, value: bool) -> None:
        # a widget not in a layout yet, e.g. of a page built as it's shown, would show as a
        # window of its own: it shows with the parent it's given
        # one the app shows or hides itself, e.g. a view rendered alone, follows the view
        if (
            value
            and isinstance(renderer_object, QWidget)
            and renderer_object.parentWidget() is None
            and not isinstance(renderer_object, (QMainWindow, QDialog))
            and not renderer_object.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
        ):
            return
        renderer_object.setVisible(value)
        # what an enlarged view shows again when it is put back (`QEnlarger`)
        if not value or renderer_object.property(VIEW_HIDDEN):
            renderer_object.setProperty(VIEW_HIDDEN, not value)

    @staticmethod
    def _refresh_enabled(_view: TView, renderer_object: TWidget, value: bool) -> None:
        renderer_object.setEnabled(value)

    @staticmethod
    def _refresh_tooltip(_view: TView, renderer_object: TWidget, value: str) -> None:
        renderer_object.setToolTip(plain_tool_tip(value))

    def _refresh_can_enlarge(self, view: TView, widget: TWidget, value: bool) -> None:
        if value and self._enlarger is None:
            assert isinstance(widget, QWidget)  # a view that can enlarge has a widget
            self._enlarger = QEnlarger(widget, self._grow)
            self._place_enlarge_button(self._enlarger)
            # unchanged, the view's texts: only a new value reaches a handler before the view
            texts = cast("EnlargeMixin", view)
            self._enlarger.set_enlarge_text(texts.enlarge_text)
            self._enlarger.set_restore_text(texts.restore_text)
        if self._enlarger is not None:
            self._enlarger.set_shown(shown=value)

    def _refresh_enlarge_text(self, _view: TView, _widget: TWidget, value: str) -> None:
        if self._enlarger is not None:
            self._enlarger.set_enlarge_text(value)

    def _refresh_restore_text(self, _view: TView, _widget: TWidget, value: str) -> None:
        if self._enlarger is not None:
            self._enlarger.set_restore_text(value)

    def _place_enlarge_button(self, _enlarger: QEnlarger) -> None:
        """Put the button enlarging the view in its widget; over its corner by default."""

    def _grow(self, *, grows: bool) -> None:
        """Give the widget all the height it gets while enlarged (`grows`), then its own again.

        The view's own height, if it has one, is a maximum, then again its height. A renderer
        whose widget holds that height elsewhere, e.g. in a canvas, overrides it.
        """
        widget = self._rendered_object
        assert isinstance(widget, QWidget)  # a view that can enlarge has a widget
        if grows:
            widget.setMaximumHeight(_QWIDGETSIZE_MAX)
        elif self.has_attr("height"):
            self.refresh_attribute("height", getattr(self._view, "height"))  # noqa: B009 (not every view has one)

    def _invalid_refresher(self, name: str) -> Callable[[TView, TWidget, Any], None]:
        """Restyle the field once the row's attribute `name` changes to the given value."""

        def refresh(view: TView, renderer_object: TWidget, value: Any) -> None:
            is_invalid = isinstance(view, FormRowView) and view.is_invalid_once(name, value)
            self._mark_invalid(renderer_object, is_invalid=is_invalid)

        return refresh

    def _mark_invalid(self, renderer_object: TWidget, *, is_invalid: bool) -> None:
        assert isinstance(renderer_object, QWidget)  # a field renderer's
        style = self._invalid_style if is_invalid else None
        if style is None:
            set_theme_style(renderer_object)
        else:
            set_theme_style(
                renderer_object,
                lambda: style.format(
                    error=theme_color("error", "red"), text=theme_text_color("error", "red")
                ),
            )

    def _refresh_refused_text(self, _view: TView, renderer_object: TWidget, value: str) -> None:
        self._mark_invalid(renderer_object, is_invalid=value != "")


#: Qt's largest widget size, a widget's maximum when nothing limits it
_QWIDGETSIZE_MAX = 16777215
