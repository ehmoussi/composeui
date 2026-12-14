"""How Qt draws a `LineStyle`: the style of its pen."""

from __future__ import annotations

from qtpy.QtCore import Qt
from typing_extensions import assert_never

from composeui.core.view import LineStyle


def pen_style(style: LineStyle) -> Qt.PenStyle:
    """Get the style of the pen that draws a line in `style`: a series', a shape's."""
    if style is LineStyle.SOLID:
        return Qt.PenStyle.SolidLine
    if style is LineStyle.DASHED:
        return Qt.PenStyle.DashLine
    if style is LineStyle.DOTTED:
        return Qt.PenStyle.DotLine
    if style is LineStyle.DASH_DOT:
        return Qt.PenStyle.DashDotLine
    assert_never(style)
