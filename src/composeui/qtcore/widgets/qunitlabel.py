"""A number field's unit, shown in the field against its right edge."""

from __future__ import annotations

from qtpy.QtCore import QEvent, QObject, QSize, Qt
from qtpy.QtGui import QPainter, QPaintEvent, QPalette
from qtpy.QtWidgets import QLineEdit, QSpinBox, QStyle, QStyleOptionFrame, QWidget
from typing_extensions import override

#: the room that Qt leaves at each side of a field's text (`QLineEditPrivate::horizontalMargin`)
_TEXT_MARGIN = 2


class QUnitSpinBox(QSpinBox):
    """A spin box as wide as its number and the unit in its field: Qt's hint is the number's."""

    @override
    def sizeHint(self) -> QSize:
        return self._with_unit(super().sizeHint())

    @override
    def minimumSizeHint(self) -> QSize:
        return self._with_unit(super().minimumSizeHint())

    def _with_unit(self, hint: QSize) -> QSize:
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
