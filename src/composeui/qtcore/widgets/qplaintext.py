"""View text that Qt shows as it is, never read as HTML nor as a shortcut.

A `QLabel` and a tooltip guess their text's format: a text that looks like HTML, such as
`<b>x</b>`, would show as rich text, its tags hidden and its links clickable. A button, a
check box, a menu, an action, a tab and a group box take a `&` for the mark of a shortcut's letter:
`R&D` would show as `RD`. A label, a tooltip, an accessible name and a list's item take none.
A label of a pyqtgraph plot, such as its title, always reads HTML: `plain_html` escapes its text.
"""

from __future__ import annotations

import html
import re

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QLabel

#: how a widget that paints its own text draws a `plain_title`, at the left: each ``&&`` as ``&``
TITLE_FLAGS = (
    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextShowMnemonic
)


def plain_label() -> QLabel:
    """Get a label that shows its text as plain text."""
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def plain_title(text: str) -> str:
    """Get `text` as a title that shows each ``&``, on a button, a tab, a menu or a group box.

    Qt takes a single ``&`` there for the mark of a shortcut's letter, and draws ``&&`` as one
    ``&``. The widget's own ``text()`` then holds the ``&&``.
    """
    return text.replace("&", "&&")


def plain_html(text: str) -> str:
    """Get `text` as HTML that shows it as it is, for a label that only takes HTML.

    The titles, the axes' titles and the legend's names of a plot of pyqtgraph are such labels.
    """
    # HTML shows one space for several, and none at an end
    spaced = re.sub(r"^ +| +$| {2,}", lambda run: "\u00a0" * len(run[0]), text)
    return html.escape(spaced, quote=False)


def plain_tool_tip(text: str) -> str:
    """Get `text` as a tooltip that shows it as it is.

    A tooltip has no plain format: a text with a tag is escaped as rich text instead.
    """
    if "<" not in text:
        return text  # no tag: Qt shows it as plain text
    return "<p>{}</p>".format(plain_html(text).replace("\n", "<br>"))
