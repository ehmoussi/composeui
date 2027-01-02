"""A form's layout that knows how low its rows can go, such as a table that scrolls itself."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtWidgets import QFormLayout
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtWidgets import QLayoutItem, QWidget

_ROLE = QFormLayout.ItemRole


class QLeastFormLayout(QFormLayout):
    """A `QFormLayout` whose least height for a width counts the least height of its views.

    Qt's own gives the height that they ask for: that of every row of a large table, once a text
    that wraps makes the form's height depend on its width. An area that scrolls (`QDialogArea`)
    would then draw them all.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        #: the least height at each width asked, until a view changes: one layout asks several times
        #: for the same two or three widths, and each goes through every row
        self._least_heights: dict[int, int] = {}
        super().__init__(parent)

    @override
    def invalidate(self) -> None:
        self._least_heights.clear()
        super().invalidate()

    @override
    def minimumHeightForWidth(self, width: int) -> int:
        height = self._least_heights.get(width)
        if height is None:
            height = self._least_heights[width] = self._least_height(width)
        return height

    def _least_height(self, width: int) -> int:
        height = self.heightForWidth(width)
        for row in range(self.rowCount()):
            label = self.itemAt(row, _ROLE.LabelRole)
            field = self.itemAt(row, _ROLE.FieldRole) or self.itemAt(row, _ROLE.SpanningRole)
            beside = 0 if label is None else label.sizeHint().height()
            wanted, least = _heights(field, width)
            height -= max(wanted, beside) - max(least, beside)
        return height


def _heights(item: Optional[QLayoutItem], width: int) -> tuple[int, int]:
    """Get the height that `item` asks for, and its least one; 0 when it's hidden."""
    if item is None or item.isEmpty():
        return (0, 0)
    if item.hasHeightForWidth():
        # a field is narrower than its form, which changes both heights alike
        return (item.heightForWidth(width), item.minimumHeightForWidth(width))
    return (item.sizeHint().height(), item.minimumSize().height())
