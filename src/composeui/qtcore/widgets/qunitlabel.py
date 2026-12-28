"""A number field's unit, shown in the field against its right edge, and its spin box."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt
from qtpy.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent, QPalette
from qtpy.QtWidgets import QAbstractSpinBox, QLineEdit, QSpinBox, QStyle, QStyleOptionFrame, QWidget
from typing_extensions import override

from composeui.qtcore.theme import theme_color

if TYPE_CHECKING:
    from collections.abc import Callable

#: the room that Qt leaves at each side of a field's text (`QLineEditPrivate::horizontalMargin`)
_TEXT_MARGIN = 2
#: a spin box's widest range: Qt's holds a 32-bit int
_WIDEST = (-(2**31), 2**31 - 1)


class QUnitSpinBox(QSpinBox):
    """A spin box as wide as its number and the unit in its field: Qt's hint is the number's.

    It takes any number that Qt can hold: only its arrows and its width follow `set_limits`. It
    shows no number while `has_number` is False, where Qt puts the last one back.
    """

    def __init__(self) -> None:
        super().__init__()
        #: whether the field has a number, as its view does: set as the view's value changes
        self.has_number = True
        #: the text left in the field without a number, such as "-"; "" for an empty one
        self.unread_text = ""
        self._limits = _WIDEST
        self._is_measured = False  # by Qt, for its width
        self._is_invalid = False
        self.setRange(*_WIDEST)

    def set_invalid(self, *, is_invalid: bool) -> None:
        """Draw a border in the theme's error color, or none."""
        if is_invalid != self._is_invalid:
            self._is_invalid = is_invalid
            self.update()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self._is_invalid:
            painter = QPainter(self)
            painter.setPen(QColor(theme_color("error", "red")))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
            if self.hasFocus():  # over the style's own border of the focus, which hides the first
                painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
            painter.end()

    def set_limits(self, minimum: int | None, maximum: int | None) -> None:
        """Keep the numbers that the arrows give from `minimum` to `maximum`, None for none."""
        self._limits = (
            _WIDEST[0] if minimum is None else minimum,
            _WIDEST[1] if maximum is None else maximum,
        )
        self.setRange(*_WIDEST)  # the same: Qt measures its width again
        self.updateGeometry()

    @override
    def sizeHint(self) -> QSize:
        return self._with_unit(super().sizeHint)

    @override
    def minimumSizeHint(self) -> QSize:
        return self._with_unit(super().minimumSizeHint)

    @override
    def textFromValue(self, val: int) -> str:
        # the text that Qt writes as an edit ends; the same text keeps what Ctrl+Z puts back
        if self._is_measured and val in _WIDEST:
            val = self._limits[_WIDEST.index(val)]
        elif not self.has_number:
            return self.unread_text
        return super().textFromValue(val)

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if is_enter and not self.has_number:
            # as Qt does, which also forgets what Ctrl+Z puts back
            event.ignore()
            self.editingFinished.emit()
        else:
            super().keyPressEvent(event)

    @override
    def stepEnabled(self) -> QAbstractSpinBox.StepEnabledFlag:
        flags = QAbstractSpinBox.StepEnabledFlag
        enabled = flags.StepNone
        if not self.has_number or self._stepped(1) != self.value():
            enabled |= flags.StepUpEnabled
        if not self.has_number or self._stepped(-1) != self.value():
            enabled |= flags.StepDownEnabled
        return enabled

    @override
    def stepBy(self, steps: int) -> None:
        if self.has_number:
            super().stepBy(self._stepped(steps) - self.value())
        else:  # no number to step from: the last one, in the limits, which Qt may not report
            self.has_number, self.unread_text = True, ""
            with QSignalBlocker(self):
                self.setValue(self._stepped(0))
            self.valueChanged.emit(self.value())

    def _stepped(self, steps: int) -> int:
        """Get the number `steps` away in the limits: from one out of them, the nearest limit."""
        lowest, highest = self._limits
        return max(lowest, min(self.value() + steps, highest))

    def _with_unit(self, get_hint: Callable[[], QSize]) -> QSize:
        # Qt measures the texts of its range: those of the limits, also without a number
        self._is_measured = True
        try:
            hint = get_hint()
        finally:
            self._is_measured = False
        return QSize(hint.width() + self.lineEdit().textMargins().right(), hint.height())


class QUnitLabel(QWidget):
    """The unit of `field`, e.g. "MHz", in the placeholder's color, against its right edge.

    The field's text stops before it: a text margin keeps its room. A click on it goes to the
    field. It isn't part of the field's text, so it never reaches the view's value.

    Drawn in the field's font, not a `QLabel`: a style sheet of the app gives each widget its
    own font, so a label's would differ from its field's.
    """

    def __init__(self, field: QLineEdit) -> None:
        super().__init__(field)
        self._field = field
        self._unit = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        field.installEventFilter(self)

    @property
    def unit(self) -> str:
        """The unit shown, "" for none."""
        return self._unit

    def set_unit(self, unit: str) -> None:
        """Show `unit`, or nothing for ""."""
        self._unit = unit
        self.setVisible(unit != "")
        self._place()
        self.update()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._place()
        return False

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setFont(self._field.font())
        # a disabled field's text is paler than its placeholder: the unit is dimmed as the text
        role = QPalette.ColorRole.PlaceholderText if self.isEnabled() else QPalette.ColorRole.Text
        painter.setPen(self._field.palette().color(role))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._unit)
        painter.end()

    def _place(self) -> None:
        """Put the unit at the right of the field's text, and keep the text out of its room."""
        field = self._field
        right = 0
        if self._unit != "":
            metrics = field.fontMetrics()
            width, height = metrics.horizontalAdvance(self._unit), metrics.height()
            right = width + 2 * _TEXT_MARGIN
            # inside the field's frame and its padding, as far from them as the text at its left
            option = QStyleOptionFrame()
            option.initFrom(field)
            if field.hasFrame():
                option.lineWidth = field.style().pixelMetric(
                    QStyle.PixelMetric.PM_DefaultFrameWidth, option, field
                )
            contents = field.style().subElementRect(
                QStyle.SubElement.SE_LineEditContents, option, field
            )
            self.setGeometry(
                contents.x() + contents.width() - _TEXT_MARGIN - width,
                contents.y() + (contents.height() - height + 1) // 2,  # on the text's line
                width,
                height,
            )
        margins = field.textMargins()
        if right != margins.right():
            field.setTextMargins(margins.left(), margins.top(), right, margins.bottom())
            spin_box = field.parentWidget()
            if isinstance(spin_box, QUnitSpinBox):
                spin_box.updateGeometry()
