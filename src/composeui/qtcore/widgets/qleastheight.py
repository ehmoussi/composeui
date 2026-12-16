"""The least height of a widget that fills its column (`Fill`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QEvent, QObject
from typing_extensions import override

if TYPE_CHECKING:
    from qtpy.QtWidgets import QWidget


class QLeastHeight(QObject):
    """Keep `widget` at least `height` pixels tall, or as tall as its views need if taller.

    Qt takes a widget's `minimumHeight` in place of what its layout needs: a row or tabs
    with a small one would cut a taller view in them. So it follows what the layout needs,
    each time Qt asks for it again.
    """

    def __init__(self, widget: QWidget, height: int) -> None:
        super().__init__(widget)
        self._widget = widget
        self._height = height
        self._is_kept = True
        widget.installEventFilter(self)
        self._apply()

    def set_kept(self, *, is_kept: bool) -> None:
        """Keep the least height, or not while a view in the widget, or itself, is enlarged."""
        self._is_kept = is_kept
        self._apply()

    def _apply(self) -> None:
        needed = max(self._height, self._widget.minimumSizeHint().height())
        self._widget.setMinimumHeight(needed if self._is_kept else 0)

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self._apply()
        return super().eventFilter(watched, event)
