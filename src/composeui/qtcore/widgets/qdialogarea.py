"""The part of a dialog that scrolls: its text and what it holds, above its buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QEvent, QObject, QSize, Qt
from qtpy.QtWidgets import QVBoxLayout, QWidget
from typing_extensions import override

from composeui.qtcore.widgets.qpagearea import QPageArea

if TYPE_CHECKING:
    from typing import Optional, Union

#: the least height that the area keeps for a content that is higher: a few lines
_LEAST_HEIGHT = 80


class _Column(QWidget):
    """The views of the area, which scrolls them once they need more than their least height."""

    def __init__(self) -> None:
        super().__init__()
        self.views = QVBoxLayout(self)
        self.views.setContentsMargins(0, 0, 0, 0)

    @override
    def heightForWidth(self, width: int) -> int:
        # the area asks for it to scroll
        return self._roomy(
            self.views.totalMinimumHeightForWidth(width), self.views.totalHeightForWidth(width)
        )

    @override
    def minimumSizeHint(self) -> QSize:
        least = super().minimumSizeHint()
        return QSize(least.width(), self._roomy(least.height(), self.sizeHint().height()))

    def _roomy(self, least: int, wanted: int) -> int:
        """Get the height of the views, from their least height and the one that they ask for.

        A table that scrolls itself takes the room left, not the height of all its rows, each of
        which would be drawn. Without room left, the area scrolls anyway: a chart or a table then
        gets up to the height of the area more, rather than its least height, a few lines.
        """
        area = self.parentWidget()  # the area's viewport
        room = 0 if area is None else area.height()
        return least if least <= room else min(wanted, least + room)


class QDialogArea(QPageArea):
    """A dialog's views in a column, which scrolls once the dialog is lower than they need.

    It asks for the column's own height at each width, and again at each change of the column, so
    that a dialog fits its content as without the area.
    """

    def __init__(
        self, most_height: Optional[int] = None, *, follows: Optional[QWidget] = None
    ) -> None:
        #: the most height that it asks for, whatever its views need: None for no limit
        self._most_height = most_height
        #: its only view, if it shows and hides with it: a hidden area leaves no gap
        self._followed = follows
        self._content = _Column()
        super().__init__(self._content)
        self.views = self._content.views
        self.verticalScrollBar().rangeChanged.connect(self._follow_range)
        self._follow_range()
        if follows is not None:
            self.setVisible(not follows.isHidden())
            follows.installEventFilter(self)

    @override
    def minimumSizeHint(self) -> QSize:
        least = self._content.minimumSizeHint()
        bar = self.verticalScrollBar()
        # beside the views, not over them: else they would scroll sideways too
        bar_width = bar.sizeHint().width() if bar.maximum() > 0 else 0
        return QSize(least.width() + bar_width, min(least.height(), _LEAST_HEIGHT))

    @override
    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        return QSize(hint.width(), self._capped(hint.height()))

    @override
    def hasHeightForWidth(self) -> bool:
        return self.views.hasHeightForWidth()

    @override
    def heightForWidth(self, width: int) -> int:
        return self._capped(self.views.totalHeightForWidth(width))

    def show_field(self, field: QWidget) -> None:
        """Scroll to `field`, which takes the focus: to its cursor alone in one too high."""
        if field.height() <= self.viewport().height():
            center = field.mapTo(self._content, field.rect().center())
            self.ensureVisible(center.x(), center.y(), 0, field.height() // 2 + 1)
        else:
            self.ensureWidgetVisible(field)

    def _capped(self, height: int) -> int:
        return height if self._most_height is None else min(height, self._most_height)

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._followed:
            if event.type() in {QEvent.Type.ShowToParent, QEvent.Type.HideToParent}:
                self.setVisible(event.type() == QEvent.Type.ShowToParent)
            return False
        is_handled = super().eventFilter(watched, event)
        if event.type() == QEvent.Type.LayoutRequest:  # only its column's reach it
            self.updateGeometry()
        return is_handled

    def _follow_range(self, *_range: Union[int, None]) -> None:
        """Take the keys that scroll, once it scrolls without a field that would bring them."""
        takes_keys = self.verticalScrollBar().maximum() > 0 and not any(
            widget.focusPolicy() & Qt.FocusPolicy.TabFocus and widget.isVisibleTo(self)
            for widget in self._content.findChildren(QWidget)
        )
        policy = Qt.FocusPolicy.StrongFocus if takes_keys else Qt.FocusPolicy.NoFocus
        self.setFocusPolicy(policy)
        self.updateGeometry()
