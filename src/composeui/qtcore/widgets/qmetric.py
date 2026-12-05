from __future__ import annotations

from typing import Any

from qtpy.QtCore import Qt
from qtpy.QtGui import QColor
from qtpy.QtWidgets import QVBoxLayout, QWidget

from composeui.qtcore.theme import theme_color
from composeui.qtcore.widgets.qplaintext import plain_label

#: the badge's text color and its tint behind, for a rise and a fall; readable on a light
#: and a dark palette alike
_FLAT_STYLE = "QLabel { background: rgba(128, 128, 128, 0.15); }"
_BADGE_STYLE = "QLabel { border-radius: 4px; padding: 1px 6px; }"


class QMetric(QWidget):
    """A metric: its label, its value in a large bold font, then its change as a badge."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = plain_label()
        layout.addWidget(self.label)
        self.value = plain_label()
        font = self.value.font()
        font.setPointSizeF(font.pointSizeF() * 2)
        font.setBold(True)
        self.value.setFont(font)
        layout.addWidget(self.value)
        self.badge = plain_label()
        self.badge.setVisible(False)
        # as wide as its text, not the column
        layout.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def set_delta(self, badge: str, sign: int) -> None:
        """Show `badge`, colored by the `sign` of its change; an empty one hides it."""
        self.badge.setText(badge)
        self.badge.setVisible(badge != "")
        tint = (
            _tint(theme_color("success", "#16a34a"))
            if sign > 0
            else _tint(theme_color("error", "#dc2626"))
            if sign < 0
            else _FLAT_STYLE
        )
        self.badge.setStyleSheet(f"{_BADGE_STYLE} {tint}")


def _tint(color: str) -> str:
    """Get the badge's style in `color`, on a tint of it."""
    rgb = QColor(color)
    background = f"rgba({rgb.red()}, {rgb.green()}, {rgb.blue()}, 0.15)"
    return f"QLabel {{ color: {color}; background: {background}; }}"
