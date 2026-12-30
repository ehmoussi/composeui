"""A button that enlarges a widget to its window, and puts it back (`EnlargeMixin`)."""

from __future__ import annotations

import contextlib
import functools
from typing import TYPE_CHECKING, Protocol

from qtpy.QtCore import QEvent, QObject, Qt
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QLayout,
    QMainWindow,
    QSizePolicy,
    QStyle,
    QToolButton,
    QWidget,
)
from typing_extensions import override

from composeui.qtcore.widgets.qcapped import place_in_row
from composeui.qtcore.widgets.qleastheight import QLeastHeight
from composeui.qtcore.widgets.qplaintext import plain_title

if TYPE_CHECKING:
    from collections.abc import Callable

#: a widget's property that its renderer sets while its view is hidden: putting a view back
#: shows again only the widgets that it hid, not one that the app hid meanwhile
VIEW_HIDDEN = "composeui_view_hidden"
#: the button's space from the widget's corner, in pixels
_MARGIN = 4


class Grow(Protocol):
    """Give a widget all the height it gets (`grows`), or its own height again."""

    def __call__(self, *, grows: bool) -> None: ...


class QEnlarger(QObject):
    """Enlarge `widget` to its window's central area, then put it back, with a button.

    Enlarging hides the widgets around it, at each level up to the window's central widget
    (a dialog's whole window), so the layouts give it their space. Putting it back shows them
    again: Qt lays them out as they were, and the scroll areas get their positions back. The
    widget itself never moves, which a VTK canvas would not survive. `grow` gives a widget
    with a height of its own all the height it gets (True), then its own again (False).

    The button sits over the widget's top right corner, unless `place_button` puts it in
    the widget's own layout. Escape puts the widget back too, unless the widget with the
    focus takes it, e.g. a search field holding text. Hidden or disabled, the widget goes back.
    """

    def __init__(self, widget: QWidget, grow: Grow) -> None:
        super().__init__(widget)
        self._widget = widget
        self._grow = grow
        self.button = QToolButton(widget)
        self.button.setAutoRaise(True)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.button.clicked.connect(self.toggle)
        self._is_over = True
        self._shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), widget)
        self._shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._shortcut.setEnabled(False)
        self._shortcut.activated.connect(self.restore)
        self._texts = ("", "")
        #: the widget's own size policy while it is enlarged; None in its place
        self._policy: QSizePolicy | None = None
        self._hidden: list[QWidget] = []
        #: the widgets up to the window: PySide drops the Python object of one that Qt made,
        #: such as a scroll area's viewport, with those of the hidden widgets that Qt made in
        #: it, such as tab bars, which could then not be shown again
        self._ancestors: list[QWidget] = []
        #: the least heights of the widget and of those around it: the window can be shorter
        self._least_heights: list[QLeastHeight] = []
        #: the scroll areas and their positions: PySide can drop a scroll bar's Python object
        self._scrolls: list[tuple[QAbstractScrollArea, int, int]] = []
        #: the layouts' vertical alignments taken from the widgets up to the window
        self._alignments: list[tuple[QLayout, QWidget, Qt.AlignmentFlag]] = []
        #: shows the widgets hidden again if the widget is deleted while enlarged
        self._on_destroyed: Callable[..., None] | None = None
        widget.installEventFilter(self)
        self._show_state()

    @property
    def is_enlarged(self) -> bool:
        return self._policy is not None

    def place_button(self, place: Callable[[QToolButton], None]) -> None:
        """Put the button with `place`, e.g. in the widget's header, rather than over it."""
        self._is_over = False
        place(self.button)

    def set_enlarge_text(self, text: str) -> None:
        """Name the button by what it does while the widget is in its place."""
        self._texts = (text, self._texts[1])
        self._show_state()

    def set_restore_text(self, text: str) -> None:
        """Name the button by what it does while the widget is enlarged."""
        self._texts = (self._texts[0], text)
        self._show_state()

    def set_shown(self, *, shown: bool) -> None:
        """Show the button or not; hiding it puts the widget back."""
        if not shown:
            self.restore()
        self.button.setVisible(shown)

    def toggle(self) -> None:
        if self.is_enlarged:
            self.restore()
        else:
            self.enlarge()

    def enlarge(self) -> None:
        widget = self._widget
        window = widget.window()
        top = window.centralWidget() if isinstance(window, QMainWindow) else window
        # up to the window's central widget; a view in a sidebar, outside it, up to the window
        child, parent = widget, widget.parentWidget()
        while child is not top and parent is not None:
            self._ancestors.append(parent)
            self._free_height(child, parent)
            self._hide_beside(child, parent)
            self._least_heights += child.findChildren(
                QLeastHeight, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            child, parent = parent, parent.parentWidget()
        self._policy = QSizePolicy(widget.sizePolicy())
        policy = widget.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Expanding)
        widget.setSizePolicy(policy)
        for least_height in self._least_heights:
            least_height.set_kept(is_kept=False)
        self._grow(grows=True)
        # deleted with the widget, this object can't show them: a function holding them can
        self._on_destroyed = functools.partial(
            _put_back, list(self._hidden), list(self._least_heights), list(self._ancestors)
        )
        widget.destroyed.connect(self._on_destroyed)
        self._shortcut.setEnabled(True)
        self._show_state()

    def restore(self) -> None:
        if self._policy is None:
            return
        widget = self._widget
        widget.destroyed.disconnect(self._on_destroyed)
        self._on_destroyed = None
        widget.setSizePolicy(self._policy)
        self._policy = None
        self._grow(grows=False)  # after the policy: the view's height can have changed it
        _put_back(self._hidden, self._least_heights, self._ancestors)
        self._hidden = []
        self._ancestors = []
        self._least_heights = []
        # the scroll areas' contents laid out at their sizes first, else Qt clips the positions
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        for layout, child, alignment in self._alignments:
            layout.setAlignment(child, alignment)
        self._alignments = []
        # its alignment in a row follows its cap, which can have changed meanwhile
        place_in_row(widget)
        for area, horizontal, vertical in self._scrolls:
            area.horizontalScrollBar().setValue(horizontal)
            area.verticalScrollBar().setValue(vertical)
        self._scrolls = []
        self._shortcut.setEnabled(False)
        self._show_state()

    def _free_height(self, child: QWidget, parent: QWidget) -> None:
        """Let `child` take all the height that `parent`'s layout gives, not its own.

        A layout neither grows nor stretches a widget it aligns vertically, such as a view at
        its row's top (`vertical_align`).
        """
        layout = parent.layout()
        index = -1 if layout is None else layout.indexOf(child)
        item = None if layout is None or index < 0 else layout.itemAt(index)
        if item is None or not item.alignment() & Qt.AlignmentFlag.AlignVertical_Mask:
            return
        assert layout is not None  # an item found in it
        self._alignments.append((layout, child, item.alignment()))
        layout.setAlignment(child, item.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask)

    def _hide_beside(self, child: QWidget, parent: QWidget) -> None:
        """Hide the widgets that `parent` shows beside `child`, and note what to put back."""
        if isinstance(parent, QAbstractScrollArea):
            # its scroll bars, not views: only their positions change
            self._scrolls.append(
                (parent, parent.horizontalScrollBar().value(), parent.verticalScrollBar().value())
            )
            return
        siblings = parent.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
        for sibling in siblings:
            if sibling is not child and not sibling.isWindow() and not sibling.isHidden():
                sibling.hide()
                self._hidden.append(sibling)

    def _show_state(self) -> None:
        enlarge, restore = self._texts
        text = restore if self.is_enlarged else enlarge
        icon = (
            QStyle.StandardPixmap.SP_TitleBarNormalButton
            if self.is_enlarged
            else QStyle.StandardPixmap.SP_TitleBarMaxButton
        )
        self.button.setIcon(self.button.style().standardIcon(icon))
        self.button.setText(plain_title(text))
        self.button.setToolTip(text)
        self.button.setAccessibleName(text)
        self._place_over()

    def _place_over(self) -> None:
        if not self._is_over:
            return
        button = self.button
        button.adjustSize()
        button.move(self._widget.width() - button.width() - _MARGIN, _MARGIN)
        button.raise_()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place_over()
        elif event.type() == QEvent.Type.Hide and not event.spontaneous():
            # its page changed, or its view was hidden or taken away: not the window minimized
            self.restore()
        elif event.type() == QEvent.Type.EnabledChange and not self._widget.isEnabled():
            # its view, or one around it, disabled: so are the button and Escape, which can't
            # put it back any more
            self.restore()
        return super().eventFilter(watched, event)


def _put_back(
    widgets: list[QWidget], least_heights: list[QLeastHeight], _ancestors: list[QWidget]
) -> None:
    """Show `widgets` again, except one deleted or whose view was hidden meanwhile.

    Keep `least_heights` again too, except that of a widget deleted. `_ancestors` is only held
    until then, for the Python objects of `widgets` (`QEnlarger._ancestors`).
    """
    for widget in widgets:
        _show(widget)
    for least_height in least_heights:
        with contextlib.suppress(RuntimeError):
            least_height.set_kept(is_kept=True)


def _show(widget: QWidget) -> None:
    try:
        # a window now: its view was taken away, and Qt deletes it later
        if not widget.property(VIEW_HIDDEN) and not widget.isWindow():
            widget.show()
    except RuntimeError:  # deleted with its view
        return
