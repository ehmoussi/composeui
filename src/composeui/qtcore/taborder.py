"""The place in Tab's order of the widgets built, or moved, after their window shows.

Qt puts a new widget after all those of the window, whatever its place in the layout.

Nothing here reads Tab's order with `nextInFocusChain`: PySide then takes the next widget, and the
window after the last one, for a child of the one before it. It no longer deletes them in order,
which can crash the app.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QAbstractScrollArea, QSplitter, QWidget

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

_END = "tab_end"


def tab_anchor(parent: QWidget) -> QWidget:
    """Add to `parent` a widget, never shown, that keeps its place for Tab, and return it.

    The fields that change after it are put in order from it (`put_in_tab_order`).
    """
    anchor = QWidget(parent)
    anchor.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    anchor.hide()  # Tab skips it
    return anchor


def _parts(widget: QWidget) -> Iterator[QWidget]:
    """Get the widgets that move one after the other: the panes and the borders of a splitter.

    A splitter takes each of its children for a pane: it can't hold the mark of its end.
    """
    if isinstance(widget, QSplitter):
        for index in range(widget.count()):
            pane = widget.widget(index)
            assert pane is not None
            yield from _parts(pane)
            yield widget.handle(index)
    else:
        yield widget


def end_tab_order(widget: QWidget) -> None:
    """Mark the end of the fields of `widget`, built and not in its window yet.

    `put_in_tab_order` then moves all that `widget` holds, up to this mark. A field alone, such as
    a combo box, gets none: Qt takes one out of Tab's order when its proxy is set.
    """
    for part in _parts(widget):
        is_field_alone = (
            part.focusPolicy() != Qt.FocusPolicy.NoFocus
            and part.focusProxy() is None
            and not isinstance(part, QAbstractScrollArea)
        )
        if not is_field_alone:
            tab_anchor(part).setObjectName(_END)


def _end_of(widget: QWidget) -> Optional[QWidget]:
    return widget.findChild(QWidget, _END, Qt.FindChildOption.FindDirectChildrenOnly)


def put_in_tab_order(
    first: QWidget, widgets: Sequence[QWidget], placed: Sequence[QWidget] = ()
) -> None:
    """Make Tab go from `first`, a field alone or a `tab_anchor`, through `widgets` in turn.

    Each is a field alone, such as a button, or has its end marked (`end_tab_order`). Those of
    `placed` already follow `first` in that order: only the ones that change place move.
    """
    wanted = set(widgets)
    already = set(placed)
    order = [widget for widget in placed if widget in wanted]
    before = first
    for index, widget in enumerate(widgets):
        is_placed = index < len(order) and order[index] is widget
        if not is_placed:
            if widget in already:
                order.remove(widget)
            order.insert(index, widget)
        for part in _parts(widget):
            if not is_placed:
                _move_after(before, part)
            before = _end_of(part) or part


def _move_after(before: QWidget, widget: QWidget) -> None:
    end = _end_of(widget)
    if end is None or widget.focusProxy() is not None:
        QWidget.setTabOrder(before, widget)
        return
    # `setTabOrder` moves a widget with all those up to the one in it that it gives its focus to,
    # and ignores a widget that doesn't take the focus
    policy = widget.focusPolicy()
    if policy == Qt.FocusPolicy.NoFocus:  # before: it would set that of `end` too
        widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    widget.setFocusProxy(end)
    QWidget.setTabOrder(before, widget)
    widget.setFocusProxy(None)  # type: ignore[arg-type]  # Qt takes none: it has no proxy
    if policy == Qt.FocusPolicy.NoFocus:
        widget.setFocusPolicy(policy)
