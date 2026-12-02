from __future__ import annotations

from typing import TYPE_CHECKING, Any

from qtpy.QtCore import QRect, QSize, Qt, QTimer
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtGui import QPainter, QPaintEvent
from qtpy.QtWidgets import QSlider, QStyle, QStyleOptionSlider
from typing_extensions import override

from composeui.core.view import DRAG_REPORT_DELAY_MS, SliderMixin

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui.core._views.controls import StepRules

#: pixels between the track and the value
_GAP = 8


def report_timer(parent: QSlider, report: Callable[[], object]) -> QTimer:
    """Get the timer that calls `report` once a dragged handle rests."""
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(DRAG_REPORT_DELAY_MS)
    timer.timeout.connect(report)
    return timer


class QValueSlider(QSlider):
    """A horizontal slider from `first` by `step`, its value on the right of the track.

    Its own range counts steps (positions 0 to the last), so the handle only stops on
    a step; `shown_value` is the value at the handle. The value has a slot as wide as
    the widest one. So the track keeps its length as the value changes. The style lays
    the slider out left of it (`initStyleOption`), which painting and the mouse both
    use. Beside the track rather than above the handle, the slider is no taller than a
    plain one, so its form row is as tall as the others. A drag reports its value once
    the handle rests for `DRAG_REPORT_DELAY_MS`, and on release; a key, a click
    on the track, or the wheel at once.
    """

    #: the user moved the handle to the value; never while signals are blocked
    shown_value_changed = QtSignal(object)

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(Qt.Orientation.Horizontal, *args, **kwargs)
        self.first: float = 0
        self.step: float = 1
        self.is_filled = True
        #: the arithmetic of the steps: `SliderMixin`, or `FloatSliderMixin` for decimals
        self.steps: StepRules = SliderMixin
        self.valueChanged.connect(self._emit_shown_value)
        self._report_timer = report_timer(self, self._report)
        self.sliderReleased.connect(self._report_rested)

    def shown_value(self) -> float:
        return self._value_at(self.value())

    def shown_text(self) -> str:
        """Get the value's text, painted beside the track."""
        return self._text_at(self.value())

    def _value_at(self, position: int) -> float:
        return self.steps.value_at(position, self.first, self.step)

    def _text_at(self, position: int) -> str:
        return self.steps.shown_text(self._value_at(position), self.first, self.step)

    def value_rect(self) -> QRect:
        """Get the value's slot, on the right of the track, as tall as the slider."""
        width = self._slot_width()
        return QRect(self.width() - width, 0, width, self.height())

    def _slot_width(self) -> int:
        metrics = self.fontMetrics()
        return max(metrics.horizontalAdvance(self._text_at(end)) for end in (0, self.maximum()))

    @override
    def initStyleOption(self, option: QStyleOptionSlider) -> None:
        super().initStyleOption(option)
        option.rect.setRight(option.rect.right() - self._slot_width() - _GAP)

    @override
    def sizeHint(self) -> QSize:
        # no `minimumSizeHint`: a horizontal slider's is its `sizeHint`, the slot in already
        size = super().sizeHint()
        return QSize(size.width() + self._slot_width() + _GAP, size.height())

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        if self.is_filled:
            super().paintEvent(event)
        painter = QPainter(self)
        if not self.is_filled:
            self._paint_unfilled(painter)
        align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(self.value_rect(), align, self.shown_text())
        painter.end()

    def _paint_unfilled(self, painter: QPainter) -> None:
        # Qt has no setting for the fill, which each style paints up to the handle: the
        # groove is painted with the handle at the start, then the handle where it is
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        position = option.sliderPosition
        option.subControls = QStyle.SubControl.SC_SliderGroove
        option.sliderPosition = option.sliderValue = option.minimum
        self.style().drawComplexControl(QStyle.ComplexControl.CC_Slider, option, painter, self)
        option.subControls = QStyle.SubControl.SC_SliderHandle
        option.sliderPosition = option.sliderValue = position
        self.style().drawComplexControl(QStyle.ComplexControl.CC_Slider, option, painter, self)

    def drop_report(self) -> None:
        """Forget the drag's value not reported yet: the app has set another one."""
        self._report_timer.stop()

    def _emit_shown_value(self, _position: int) -> None:
        if self.isSliderDown():
            self._report_timer.start()  # again: once the handle rests
        else:
            self._report()

    def _report_rested(self) -> None:
        if self._report_timer.isActive():
            self._report()

    def _report(self) -> None:
        self._report_timer.stop()
        self.shown_value_changed.emit(self.shown_value())
